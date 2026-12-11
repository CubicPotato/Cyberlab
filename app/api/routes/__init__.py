from flask import Blueprint, request

bp = Blueprint("api", __name__, url_prefix="/api")


def json_body() -> dict:
    """Corps JSON de la requête, ou {} s'il est absent, invalide ou n'est pas un objet."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# Les modules importent `bp` : ils doivent être chargés après sa définition.
from . import account, admin, health, notes, products  # noqa: E402,F401
