import re

from flask import current_app, jsonify
from sqlalchemy.exc import IntegrityError

from ..auth import authenticate, current_user, generate_token
from ..extension import auth, db
from ..models import User
from ..security_log import security_event
from . import bp, json_body

LOGIN_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


@bp.post("/login")
def login():
    data = json_body()
    login = data.get("login")
    password = data.get("password")

    if not isinstance(login, str) or not isinstance(password, str) or not login or not password:
        return jsonify({"error": "missing credentials"}), 400

    user = authenticate(login, password)
    if user is None:
        security_event("login_failure", status=401, user=login)
        return jsonify({"error": "invalid credentials"}), 401

    security_event("login_success", status=200, user=user.login)
    return jsonify({
        "login": user.login,
        "role": user.role,
        "token": generate_token(user),
        "expires_in": current_app.config["TOKEN_TTL"],
    })


@bp.post("/register")
def register():
    data = json_body()
    login = data.get("login")
    password = data.get("password")

    if not isinstance(login, str) or not LOGIN_PATTERN.fullmatch(login):
        return jsonify({"error": "login must be 3-32 characters: letters, digits, '_', '.', '-'"}), 400
    if not isinstance(password, str) or not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        return jsonify({
            "error": f"password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters"
        }), 400

    # le rôle n'est jamais lu dans la requête : un compte créé ici est toujours "user"
    user = User(login=login, role="user")
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "login already taken"}), 409

    security_event("user_registered", status=201, user=login)
    return jsonify(user.to_dict()), 201


@bp.get("/me")
@auth.login_required
def me():
    user = current_user()
    return jsonify({"login": user.login, "role": user.role})
