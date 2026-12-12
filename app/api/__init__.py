import json
import os

import click
from dotenv import load_dotenv
from flask import Flask
from sqlalchemy.engine import URL
from werkzeug.exceptions import HTTPException

from . import auth as auth_module  # noqa: F401  # enregistre les callbacks d'authentification
from .extension import db
from .security_log import configure_logging
from .seed import init_db
from .vuln import enabled_vulns, env_flag

load_dotenv()

# Clé connue de tous : acceptée uniquement en mode test ou debug (flask --debug run).
DEV_SECRET_KEY = "cyberlab-dev-secret-change-me"


def _database_uri() -> str:
    # URL.create échappe les caractères spéciaux (@, :, /...) du mot de passe
    port = os.getenv("DB_PORT")
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(port) if port else None,
        database=os.getenv("DB_NAME"),
    ).render_as_string(hide_password=False)


def _check_secret_key(app: Flask) -> None:
    """Refuse de démarrer sans SECRET_KEY : avec une clé connue, n'importe qui forgerait un jeton admin."""
    if app.config.get("SECRET_KEY"):
        return
    if not (app.testing or app.debug):
        raise RuntimeError(
            "SECRET_KEY is not set: generate one with 'openssl rand -hex 32' "
            "(the Docker image generates a random key when it is empty)"
        )
    app.config["SECRET_KEY"] = DEV_SECRET_KEY
    if not app.testing:
        app.logger.warning("SECRET_KEY is not set: using the insecure development key (debug mode only)")


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)

    app.config.from_mapping(
        SQLALCHEMY_DATABASE_URI=_database_uri(),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        SECRET_KEY=os.getenv("SECRET_KEY"),
        TOKEN_TTL=int(os.getenv("TOKEN_TTL") or 3600),
        # Failles volontaires du lab (défaut OFF). Voir .env.example.
        VULN_SQLI=env_flag("VULN_SQLI"),
        VULN_IDOR=env_flag("VULN_IDOR"),
        VULN_PRIVESC=env_flag("VULN_PRIVESC"),
    )

    if test_config is None:
        # configuration locale optionnelle (instance/config.py), hors tests
        app.config.from_pyfile("config.py", silent=True)
    else:
        app.config.from_mapping(test_config)

    _check_secret_key(app)

    active_vulns = enabled_vulns()
    if active_vulns:
        app.logger.warning(
            "CyberLab en MODE VULNÉRABLE (lab) — failles actives : %s", ", ".join(active_vulns)
        )

    # init_app doit venir APRÈS le chargement de la config :
    # Flask-SQLAlchemy 3 crée le moteur à ce moment-là avec l'URI courante.
    db.init_app(app)
    configure_logging()

    from .routes import bp

    app.register_blueprint(bp)

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        # réponses d'erreur en JSON, en conservant les en-têtes (Allow pour un 405, etc.)
        response = error.get_response()
        response.data = json.dumps({"error": error.name.lower()})
        response.content_type = "application/json"
        return response

    @app.cli.command("init-db")
    def init_db_command():
        """Crée les tables, met à niveau l'ancien schéma et ajoute les données de démo."""
        init_db(admin_password=os.getenv("ADMIN_PASSWORD") or "12345")
        click.echo("database ready")

    return app
