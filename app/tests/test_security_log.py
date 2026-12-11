"""Vérifie le format des événements de sécurité.

Ce format est lu par le décodeur Wazuh `cyberlab-api` : l'expression régulière ci-dessous est
l'équivalent Python de celle du décodeur (monitoring/wazuh-manager/decoders/local_decoder.xml).
"""
import re
import time
import unittest
from unittest import mock

from itsdangerous import TimestampSigner

from helpers import ADMIN, MODE, ApiTestCase

DECODER_PATTERN = re.compile(
    r"^cyberlab-api event=(\S+) srcip=(\S+) user=(\S+) method=(\w+) path=(\S+) status=(\d+) target=(\S+)$"
)


@unittest.skipUnless(MODE == "local", "les logs ne sont lisibles qu'en mode local")
class SecurityLogTests(ApiTestCase):
    def capture(self, method, path, **kwargs):
        with self.assertLogs("cyberlab.security", level="INFO") as logs:
            self.call(method, path, **kwargs)
        return [DECODER_PATTERN.match(line.split(":", 2)[2]) for line in logs.output]

    def test_login_failure_is_logged_with_client_ip(self):
        (match,) = self.capture(
            "POST", "/api/login", json={"login": "admin", "password": "bad"}, headers={"X-Real-IP": "10.6.6.6"}
        )

        self.assertIsNotNone(match)
        self.assertEqual(
            match.groups(), ("login_failure", "10.6.6.6", "admin", "POST", "/api/login", "401", "-")
        )

    def test_login_success_is_logged(self):
        (match,) = self.capture("POST", "/api/login", json={"login": ADMIN[0], "password": ADMIN[1]})

        self.assertEqual(match.group(1, 3, 6), ("login_success", "admin", "200"))

    def test_untrusted_values_cannot_break_the_log_format(self):
        (match,) = self.capture("POST", "/api/login", json={"login": 'evil user" status=200', "password": "x"})

        self.assertIsNotNone(match)
        self.assertEqual(match.group(3), "evil%20user%22%20status%3D200")
        self.assertEqual(match.group(6), "401")

    def test_admin_route_denial_is_logged(self):
        _, _, token = self.create_user("logs")
        (match,) = self.capture("GET", "/api/admin/users", token=token)

        self.assertEqual(match.group(1, 6, 7), ("access_denied", "403", "admin"))

    def test_bad_basic_auth_is_logged(self):
        (match,) = self.capture("GET", "/api/me", auth=("admin", "bad"))

        self.assertEqual(match.group(1, 3, 7), ("auth_failure", "admin", "basic"))

    def test_forged_token_is_an_auth_failure(self):
        token = self.admin_token()
        (match,) = self.capture("GET", "/api/me", token=token[:-4] + "AAAA")

        self.assertEqual(match.group(1, 6, 7), ("auth_failure", "401", "token"))

    def test_expired_token_is_not_counted_as_auth_failure(self):
        from app.api.auth import generate_token
        from app.api.extension import db
        from app.api.models import User

        issued_at = int(time.time()) - self.app.config["TOKEN_TTL"] - 60
        with self.app.app_context(), mock.patch.object(TimestampSigner, "get_timestamp", return_value=issued_at):
            admin = db.session.execute(db.select(User).where(User.login == ADMIN[0])).scalar_one()
            token = generate_token(admin)

        self.assertEqual(self.call("GET", "/api/me", token=token)[0], 401)
        (match,) = self.capture("GET", "/api/me", token=token)
        self.assertEqual(match.group(1, 6, 7), ("token_expired", "401", "token"))


if __name__ == "__main__":
    unittest.main()
