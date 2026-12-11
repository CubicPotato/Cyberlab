import unittest

from helpers import ADMIN, ApiTestCase


class LoginRouteTests(ApiTestCase):
    def test_login_accepts_valid_credentials(self):
        status, body = self.call("POST", "/api/login", json={"login": ADMIN[0], "password": ADMIN[1]})

        self.assertEqual(status, 200)
        self.assertEqual(body["login"], "admin")
        self.assertEqual(body["role"], "admin")
        self.assertTrue(body["token"])
        self.assertGreater(body["expires_in"], 0)

    def test_login_rejects_invalid_password(self):
        status, body = self.call("POST", "/api/login", json={"login": "admin", "password": "wrong"})

        self.assertEqual(status, 401)
        self.assertEqual(body, {"error": "invalid credentials"})

    def test_login_gives_same_answer_for_unknown_user(self):
        status, body = self.call("POST", "/api/login", json={"login": "nobody-here", "password": "wrong"})

        self.assertEqual(status, 401)
        self.assertEqual(body, {"error": "invalid credentials"})

    def test_login_rejects_missing_fields(self):
        for payload in ({}, {"login": "admin"}, {"password": "12345"}, {"login": 1, "password": 2}):
            with self.subTest(payload=payload):
                status, body = self.call("POST", "/api/login", json=payload)
                self.assertEqual(status, 400)
                self.assertEqual(body, {"error": "missing credentials"})

    def test_login_rejects_non_json_body(self):
        status, _ = self.call("POST", "/api/login", json=["admin", "12345"])

        self.assertEqual(status, 400)

    def test_login_only_accepts_post(self):
        status, body = self.call("GET", "/api/login")

        self.assertEqual(status, 405)
        self.assertEqual(body, {"error": "method not allowed"})


if __name__ == "__main__":
    unittest.main()
