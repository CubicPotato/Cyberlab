"""Démarrage de l'API : clé de signature obligatoire, initialisation et migration de la base."""
import os
import unittest
from unittest import mock

from sqlalchemy import text

from helpers import MODE

LOCAL_ONLY = unittest.skipUnless(MODE == "local", "teste la configuration de l'application, pas une API déployée")


def make_app(**config):
    from app.api import create_app

    return create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", **config})


@LOCAL_ONLY
class SecretKeyTests(unittest.TestCase):
    def test_refuses_to_start_without_secret_key(self):
        with mock.patch.dict(os.environ, {"SECRET_KEY": "", "FLASK_DEBUG": ""}):
            with self.assertRaisesRegex(RuntimeError, "SECRET_KEY"):
                make_app()

    def test_uses_the_configured_secret_key(self):
        with mock.patch.dict(os.environ, {"SECRET_KEY": "from-the-environment"}):
            app = make_app()

        self.assertEqual(app.config["SECRET_KEY"], "from-the-environment")

    def test_tests_can_run_without_secret_key(self):
        with mock.patch.dict(os.environ, {"SECRET_KEY": ""}):
            app = make_app(TESTING=True)

        self.assertTrue(app.config["SECRET_KEY"])


@LOCAL_ONLY
class InitDbTests(unittest.TestCase):
    def setUp(self):
        from app.api.extension import db

        self.db = db
        self.app = make_app(TESTING=True, SECRET_KEY="test-secret")
        self.context = self.app.app_context()
        self.context.push()

    def tearDown(self):
        self.db.session.remove()
        self.db.drop_all()
        self.db.engine.dispose()
        self.context.pop()

    def get_user(self, login):
        from app.api.models import User

        return self.db.session.execute(self.db.select(User).where(User.login == login)).scalar_one()

    def test_init_db_does_not_promote_an_existing_admin_login_again(self):
        from app.api.seed import init_db

        init_db(admin_password="first-password")
        admin = self.get_user("admin")
        admin.role = "user"
        self.db.session.commit()

        init_db(admin_password="other-password")

        admin = self.get_user("admin")
        self.assertEqual(admin.role, "user")
        self.assertTrue(admin.check_password("first-password"))

    def test_upgrades_the_legacy_schema(self):
        from app.api.seed import init_db

        # table users de l'ancien db/init/init-db/init.sql : pas de rôle, mots de passe en clair
        with self.db.engine.begin() as connection:
            connection.execute(text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, login VARCHAR(255) UNIQUE NOT NULL, "
                "password VARCHAR(100) NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            ))
            connection.execute(text(
                "INSERT INTO users (login, password) VALUES ('admin', '12345'), ('ancien', 'ancien-mdp')"
            ))

        init_db(admin_password="ignored")

        admin, old_user = self.get_user("admin"), self.get_user("ancien")
        self.assertEqual((admin.role, old_user.role), ("admin", "user"))
        self.assertTrue(admin.password.startswith("scrypt:"))
        self.assertTrue(admin.check_password("12345"))
        self.assertTrue(old_user.check_password("ancien-mdp"))


if __name__ == "__main__":
    unittest.main()
