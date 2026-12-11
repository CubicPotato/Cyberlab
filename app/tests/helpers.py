"""Base commune des tests.

TEST_TARGET=local (défaut) : client de test Flask sur une base SQLite en mémoire.
TEST_TARGET=prod           : requêtes HTTP vers PROD_BASE_URL, sur une base initialisée par
                             `flask --app api init-db` (admin / ADMIN_PASSWORD, 12345 par défaut).

Les tests créent leurs comptes avec un nom unique et les suppriment à la fin : ils peuvent
tourner plusieurs fois contre le même laboratoire.
"""
import logging
import os
import unittest
import uuid

MODE = os.getenv("TEST_TARGET", "local")
BASE_URL = os.getenv("PROD_BASE_URL", "http://localhost:8080").rstrip("/")
ADMIN = ("admin", os.getenv("ADMIN_PASSWORD") or "12345")
TEST_PASSWORD = "correct-horse-battery"


def unique_login(prefix: str = "test") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class ApiTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._created_user_ids = []
        if MODE == "local":
            from app.api import create_app
            from app.api.extension import db
            from app.api.seed import init_db

            cls.app = create_app({
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "SECRET_KEY": "test-secret",
            })
            with cls.app.app_context():
                db.drop_all()
                init_db(admin_password=ADMIN[1])
            cls.client = cls.app.test_client()

            # n'affiche pas les événements de sécurité pendant les tests (assertLogs les capture quand même)
            for handler in logging.getLogger("cyberlab.security").handlers:
                handler.setLevel(logging.WARNING)
        else:
            import requests

            cls.http = requests.Session()

    @classmethod
    def tearDownClass(cls):
        for user_id in cls._created_user_ids:
            cls._call("DELETE", f"/api/admin/users/{user_id}", auth=ADMIN)
        if MODE == "local":
            from app.api.extension import db

            with cls.app.app_context():
                db.session.remove()
                db.drop_all()
                db.engine.dispose()

    @classmethod
    def _call(cls, method, path, *, json=None, auth=None, token=None, params=None, headers=None):
        headers = dict(headers or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if MODE == "local":
            response = cls.client.open(
                path, method=method, json=json, auth=auth, headers=headers, query_string=params
            )
            return response.status_code, response.get_json(silent=True)

        response = cls.http.request(
            method, BASE_URL + path, json=json, auth=auth, headers=headers, params=params, timeout=10
        )
        try:
            body = response.json()
        except ValueError:
            body = None
        return response.status_code, body

    def call(self, method, path, **kwargs):
        """Renvoie (code HTTP, corps JSON ou None)."""
        return self._call(method, path, **kwargs)

    def create_user(self, prefix: str = "test"):
        """Crée un compte "user" et renvoie (login, id, jeton)."""
        login = unique_login(prefix)
        status, body = self.call("POST", "/api/register", json={"login": login, "password": TEST_PASSWORD})
        self.assertEqual(status, 201, body)
        type(self)._created_user_ids.append(body["id"])
        status, body_login = self.call("POST", "/api/login", json={"login": login, "password": TEST_PASSWORD})
        self.assertEqual(status, 200, body_login)
        return login, body["id"], body_login["token"]

    def admin_token(self) -> str:
        status, body = self.call("POST", "/api/login", json={"login": ADMIN[0], "password": ADMIN[1]})
        self.assertEqual(status, 200, body)
        return body["token"]
