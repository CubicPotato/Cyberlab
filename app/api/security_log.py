"""Journal des événements de sécurité de l'API, analysé par Wazuh.

Chaque événement est écrit sur la sortie standard sur une seule ligne :

    cyberlab-api event=login_failure srcip=172.20.0.3 user=admin method=POST path=/api/login status=401 target=-

Docker enregistre cette ligne dans le log JSON du conteneur, l'agent Wazuh la lit et le
décodeur `cyberlab-api` (monitoring/wazuh-manager/decoders/local_decoder.xml) en extrait les
champs. Le format est figé : il doit rester identique à l'expression régulière du décodeur.
"""
import logging
import sys
from urllib.parse import quote

from flask import request

LOGGER_NAME = "cyberlab.security"
logger = logging.getLogger(LOGGER_NAME)


def configure_logging() -> None:
    if logger.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def _clean(value, max_len: int) -> str:
    """Encode la valeur pour qu'elle ne contienne ni espace, ni guillemet, ni antislash."""
    if value is None or value == "":
        return "-"
    return quote(str(value)[:max_len], safe="/._-@:")


def client_ip() -> str:
    # nginx écrase l'en-tête X-Real-IP avec l'adresse réelle du client : un client ne peut pas
    # l'imposer tant que l'API n'est joignable qu'à travers nginx.
    return request.headers.get("X-Real-IP") or request.remote_addr or "-"


def security_event(event: str, *, status: int, user=None, target=None) -> None:
    logger.info(
        "cyberlab-api event=%s srcip=%s user=%s method=%s path=%s status=%s target=%s",
        event,
        _clean(client_ip(), 64),
        _clean(user, 64),
        request.method,
        _clean(request.path, 256),
        status,
        _clean(target, 64),
    )
