from functools import wraps

from flask import current_app, jsonify
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from .extension import auth, basic_auth, db, token_auth
from .models import User
from .security_log import security_event

TOKEN_SALT = "cyberlab-api-token"

# Empreinte factice vérifiée quand le login n'existe pas : le temps de réponse
# ne révèle pas si un compte existe.
_DUMMY_HASH = generate_password_hash("cyberlab-dummy-password")


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=TOKEN_SALT)


def generate_token(user: User) -> str:
    return _serializer().dumps({"uid": user.id})


def authenticate(login: str, password: str) -> User | None:
    user = db.session.execute(db.select(User).where(User.login == login)).scalar_one_or_none()
    if user is None:
        check_password_hash(_DUMMY_HASH, password)
        return None
    return user if user.check_password(password) else None


@basic_auth.verify_password
def verify_password(login, password):
    if not login or password is None:
        return None
    user = authenticate(login, password)
    if user is None:
        security_event("auth_failure", status=401, user=login, target="basic")
    return user


@token_auth.verify_token
def verify_token(token):
    if not token:
        return None
    try:
        data = _serializer().loads(token, max_age=current_app.config["TOKEN_TTL"])
    except SignatureExpired:
        # jeton authentique mais trop vieux (session ouverte depuis plus de TOKEN_TTL) :
        # événement distinct, que Wazuh ne compte pas comme une tentative de bruteforce
        security_event("token_expired", status=401, target="token")
        return None
    except BadSignature:
        security_event("auth_failure", status=401, target="token")
        return None
    uid = data.get("uid") if isinstance(data, dict) else None
    if not isinstance(uid, int):
        return None
    # None si le compte a été supprimé depuis l'émission du jeton
    return db.session.get(User, uid)


def _auth_error(status):
    message = "authentication required" if status == 401 else "forbidden"
    return jsonify({"error": message}), status


basic_auth.error_handler(_auth_error)
token_auth.error_handler(_auth_error)


def current_user() -> User:
    return auth.current_user()


def admin_required(view):
    """À placer sous @auth.login_required : refuse (403) et journalise les non-admins."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user.is_admin:
            security_event("access_denied", status=403, user=user.login, target="admin")
            return jsonify({"error": "admin role required"}), 403
        return view(*args, **kwargs)

    return wrapper
