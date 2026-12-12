"""Drapeaux des failles volontaires du lab (voir .env.example).

Toutes les failles sont désactivées par défaut : CyberLab reste durci tant qu'aucun
VULN_* n'est positionné. À n'activer que dans ce lab isolé, jamais sur un vrai service.
"""
import os

_TRUTHY = {"1", "true", "yes", "on"}

# WEAK_CREDS (seed.py) et EXPOSED_FILES (nginx) ne sont pas des drapeaux de l'app Flask,
# mais sont listés ici pour l'avertissement de démarrage.
VULN_FLAGS = ("VULN_SQLI", "VULN_WEAK_CREDS", "VULN_IDOR", "VULN_PRIVESC", "VULN_EXPOSED_FILES")


def env_flag(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in _TRUTHY


def enabled_vulns() -> list[str]:
    return [name for name in VULN_FLAGS if env_flag(name)]
