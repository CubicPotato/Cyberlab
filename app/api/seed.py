"""Création du schéma et des données de démonstration (commande `flask --app api init-db`)."""
import os
import secrets

from sqlalchemy import inspect, text

from .extension import db
from .models import HASH_PREFIXES, Note, Product, User
from .vuln import env_flag

DEMO_PRODUCTS = [
    ("Clavier mécanique", "Switchs rouges, rétroéclairage RGB, disposition AZERTY.", 89.90, 25),
    ("Souris sans fil", "Capteur 16 000 DPI, autonomie 70 h.", 39.50, 60),
    ("Écran 27 pouces", "Dalle IPS 1440p, 144 Hz.", 279.00, 8),
    ("Casque audio", "Réduction de bruit active, Bluetooth 5.3.", 129.00, 15),
    ("Webcam HD", "1080p, micro stéréo intégré.", 59.90, 30),
    ("Clé USB 64 Go", "USB 3.2, boîtier métal.", 12.90, 200),
    ("Switch réseau 8 ports", "Gigabit, non administrable.", 34.90, 12),
    ("Câble Ethernet Cat6 3 m", "Blindé, connecteurs RJ45 dorés.", 6.50, 500),
]

# Comptes de démonstration : ils possèdent des notes mais leurs mots de passe sont aléatoires.
DEMO_NOTES = {
    "alice": [
        ("Réunion lundi", "Préparer la démo du nouveau tableau de bord."),
        ("Courses", "Café, lait, piles AA."),
    ],
    "bob": [
        ("Inventaire", "Recompter les écrans 27 pouces avant vendredi."),
        ("Idées", "Ajouter un filtre par prix dans le catalogue."),
    ],
}


def init_db(admin_password: str) -> None:
    db.create_all()
    _upgrade_legacy_schema()
    _seed(admin_password)


def _upgrade_legacy_schema() -> None:
    """Met à niveau une base créée par l'ancien db/init/init-db/init.sql.

    Cet ancien schéma n'avait pas de colonne `role`, limitait `password` à 100 caractères
    (trop court pour une empreinte scrypt) et stockait les mots de passe en clair.
    """
    columns = {column["name"]: column for column in inspect(db.engine).get_columns("users")}
    with db.engine.begin() as connection:
        if "role" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'user'"))
            # l'ancien compte admin garde ses droits ; fait une seule fois, à l'ajout de la colonne
            connection.execute(text("UPDATE users SET role = 'admin' WHERE login = 'admin'"))
        password_length = getattr(columns["password"]["type"], "length", None)
        if db.engine.dialect.name == "postgresql" and password_length is not None and password_length < 255:
            connection.execute(text("ALTER TABLE users ALTER COLUMN password TYPE VARCHAR(255)"))

    for user in db.session.execute(db.select(User)).scalars():
        if not user.password.startswith(HASH_PREFIXES):
            user.set_password(user.password)
    db.session.commit()


def _get_user(login: str) -> User | None:
    return db.session.execute(db.select(User).where(User.login == login)).scalar_one_or_none()


def _seed(admin_password: str) -> None:
    # Le compte admin n'est touché qu'à sa création : un compte "admin" existant garde son rôle
    # et son mot de passe (sinon un compte "admin" recréé par /api/register deviendrait admin
    # au redémarrage suivant, et une rétrogradation serait annulée).
    if _get_user("admin") is None:
        admin = User(login="admin", role="admin")
        admin.set_password(admin_password)
        db.session.add(admin)

    for login, notes in DEMO_NOTES.items():
        if _get_user(login) is None:
            user = User(login=login, role="user")
            user.set_password(secrets.token_urlsafe(24))
            user.notes = [Note(title=title, content=content) for title, content in notes]
            db.session.add(user)

    if db.session.execute(db.select(db.func.count(Product.id))).scalar_one() == 0:
        db.session.add_all(
            Product(name=name, description=description, price=price, stock=stock)
            for name, description, price, stock in DEMO_PRODUCTS
        )

    _seed_weak_account()

    db.session.commit()


def _seed_weak_account() -> None:
    """FAILLE VOLONTAIRE (lab) : compte à mot de passe faible pour que le bruteforce aboutisse.

    Active uniquement si VULN_WEAK_CREDS=1. Le mot de passe est (ré)appliqué à chaque init-db
    pour que le changement de flag prenne effet sans recréer la base. Login et mot de passe
    configurables via VULN_WEAK_LOGIN / VULN_WEAK_PASSWORD.
    """
    if not env_flag("VULN_WEAK_CREDS"):
        return
    login = os.getenv("VULN_WEAK_LOGIN") or "demo"
    password = os.getenv("VULN_WEAK_PASSWORD") or "password123"
    user = _get_user(login)
    if user is None:
        user = User(login=login, role="user")
        db.session.add(user)
    user.set_password(password)
