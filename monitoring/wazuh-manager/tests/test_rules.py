#!/usr/bin/env python3
"""Vérifie les décodeurs et règles CyberLab avec wazuh-logtest.

Le script fabrique des lignes de log telles que l'agent les lit dans les fichiers JSON de
Docker, les envoie à wazuh-logtest dans un conteneur wazuh-manager, puis compare la règle
déclenchée par chaque ligne avec la règle attendue.

Usage :
    python monitoring/wazuh-manager/tests/test_rules.py [nom-du-conteneur-manager]

Par défaut, le conteneur est celui de la stack monitoring (monitoring-wazuh.manager-1).
Il doit avoir chargé local_decoder.xml et local_rules.xml (redémarrer le manager après une
modification).
"""
import json
import re
import subprocess
import sys
from datetime import datetime, timezone

DEFAULT_CONTAINER = "monitoring-wazuh.manager-1"
NMAP_UA = "Mozilla/5.0 (compatible; Nmap Scripting Engine; https://nmap.org/book/nse.html)"
CURL_UA = "curl/8.11.1"


def docker_line(message: str, stream: str = "stdout") -> str:
    """Une ligne telle qu'écrite par le pilote de logs json-file de Docker."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f000Z")
    # format compact identique à celui de Docker : {"log":"...","stream":"stdout","time":"..."}
    return json.dumps(
        {"log": message + "\n", "stream": stream, "time": now}, ensure_ascii=False, separators=(",", ":")
    )


def api(event, srcip, user="-", method="POST", path="/api/login", status=401, target="-"):
    return docker_line(
        f"cyberlab-api event={event} srcip={srcip} user={user} method={method} "
        f"path={path} status={status} target={target}"
    )


def nginx(srcip, url, status=200, method="GET", user_agent=CURL_UA):
    return docker_line(
        f'{srcip} - - [11/Dec/2026:16:30:00 +0100] "{method} {url} HTTP/1.1" {status} 153 "-" "{user_agent}"'
    )


# (description, ligne, règle attendue). Chaque scénario utilise sa propre IP source pour que
# les règles de corrélation (same_source_ip) ne se mélangent pas.
def scenarios():
    steps = [("chaîne de test nginx", nginx("10.0.0.1", "/wazuh-chain-test-987656", 404), "100102")]

    ip = "10.0.1.1"
    for attempt in range(1, 8):
        steps.append((f"échec de connexion {attempt}", api("login_failure", ip, "admin"), "100202"))
    steps.append(("8e échec : bruteforce", api("login_failure", ip, "admin"), "100204"))
    steps.append((
        "connexion réussie après bruteforce",
        api("login_success", ip, "admin", status=200),
        "100205",
    ))

    steps.append(("connexion réussie normale", api("login_success", "10.0.1.2", "alice", status=200), "100201"))
    steps.append((
        "jeton refusé",
        api("auth_failure", "10.0.1.3", method="GET", path="/api/me", target="token"),
        "100203",
    ))
    # jetons expirés (session restée ouverte) : ni alerte ni bruteforce, même nombreux
    for attempt in range(1, 9):
        steps.append((
            f"jeton expiré {attempt}",
            api("token_expired", "10.0.1.4", method="GET", path="/api/me", target="token"),
            "100200",
        ))

    ip = "10.0.2.1"
    for attempt in range(1, 5):
        steps.append((
            f"accès refusé {attempt}",
            api("access_denied", ip, "bob", "GET", f"/api/notes/{attempt}", 404, f"note:{attempt}"),
            "100210",
        ))
    steps.append((
        "5e accès refusé : énumération",
        api("access_denied", ip, "bob", "GET", "/api/admin/users", 403, "admin"),
        "100211",
    ))

    ip = "10.0.3.1"
    for number in range(1, 5):
        steps.append((
            f"inscription {number}",
            api("user_registered", ip, f"bot{number}", path="/api/register", status=201),
            "100220",
        ))
    steps.append((
        "5e inscription : création en masse",
        api("user_registered", ip, "bot5", path="/api/register", status=201),
        "100221",
    ))

    steps.append((
        "changement de rôle",
        api("role_changed", "10.0.4.1", "admin", "PATCH", "/api/admin/users/4", 200, "bob:admin"),
        "100222",
    ))
    steps.append((
        "suppression de compte",
        api("user_deleted", "10.0.4.1", "admin", "DELETE", "/api/admin/users/4", 204, "bob"),
        "100223",
    ))
    steps.append((
        "produit créé",
        api("product_created", "10.0.4.1", "admin", "POST", "/api/products", 201, "9"),
        "100224",
    ))

    # nginx : outils de scan reconnus à leur User-Agent, que la page existe (200) ou non (404)
    ip = "10.0.5.1"
    for number in range(1, 20):
        status = 200 if number % 2 else 404
        steps.append((
            f"requête nmap {number} ({status})",
            nginx(ip, f"/page-{number}", status, user_agent=NMAP_UA),
            "100110",
        ))
    steps.append(("20e requête nmap : scan en cours", nginx(ip, "/page-20", 404, user_agent=NMAP_UA), "100111"))

    steps.append(("recherche de /.env", nginx("10.0.6.1", "/.env", 404), "100112"))
    steps.append(("recherche de /.git/config", nginx("10.0.6.2", "/.git/config", 404), "100112"))

    # règles web natives de Wazuh, toujours actives sur les logs nginx.
    # 31103 (injection SQL) s'affine en 31106 quand le serveur a répondu 200.
    sqli = "/api/products?q=1%27%20union%20select%20login%20from%20users--"
    steps.append(("injection SQL refusée (règle native)", nginx("10.0.7.1", sqli, 400), "31103"))
    steps.append(("injection SQL avec réponse 200 (native)", nginx("10.0.7.2", sqli, 200), "31106"))
    ip = "10.0.8.1"
    for number in range(1, 14):
        steps.append((f"erreur 404 n°{number} (règle native)", nginx(ip, f"/missing-{number}", 404), "31101"))
    steps.append(("14e erreur 404 : rafale (règle native)", nginx(ip, "/missing-14", 404), "31151"))
    return steps


def run_logtest(container: str, lines: list[str]) -> list[tuple[str, str, str]]:
    result = subprocess.run(
        ["docker", "exec", "-i", container, "/var/ossec/bin/wazuh-logtest"],
        # octets bruts : sous Windows, le mode texte transformerait les \n en \r\n
        input=("\n".join(lines) + "\n").encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,  # wazuh-logtest écrit ses résultats sur stderr
        check=True,
    )
    output = result.stdout.decode("utf-8", errors="replace")
    # wazuh-logtest affiche un bloc par ligne, qui commence par "**Phase 1"
    blocks = output.split("**Phase 1:")[1:]
    if len(blocks) != len(lines):
        sys.exit(f"wazuh-logtest a renvoyé {len(blocks)} résultats pour {len(lines)} lignes :\n{output}")

    alerts = []
    for block in blocks:
        match = re.search(r"\*\*Phase 3:.*?id: '(\d+)'\s+level: '(\d+)'\s+description: '([^\n]*)'", block, re.S)
        alerts.append(match.groups() if match else ("-", "-", "aucune règle"))
    return alerts


def main() -> int:
    container = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CONTAINER
    steps = scenarios()
    alerts = run_logtest(container, [line for _, line, _ in steps])

    failures = 0
    for (name, _, expected), (rule_id, level, description) in zip(steps, alerts):
        ok = rule_id == expected
        failures += not ok
        status = "OK  " if ok else "FAIL"
        print(f"{status} {name:<40} attendu {expected:<7} obtenu {rule_id:<7} (niveau {level}) {description}")

    print(f"\n{len(steps) - failures}/{len(steps)} lignes conformes")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
