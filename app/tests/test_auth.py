import unittest

from helpers import ADMIN, TEST_PASSWORD, ApiTestCase, unique_login


class AuthFlowTests(ApiTestCase):
    def test_protected_route_accepts_valid_basic_auth(self):
        status, body = self.call("GET", "/api/me", auth=ADMIN)

        self.assertEqual(status, 200)
        self.assertEqual(body, {"login": "admin", "role": "admin"})

    def test_protected_route_rejects_invalid_basic_auth(self):
        status, body = self.call("GET", "/api/me", auth=("admin", "wrong-password"))

        self.assertEqual(status, 401)
        self.assertEqual(body, {"error": "authentication required"})

    def test_protected_route_requires_credentials(self):
        status, _ = self.call("GET", "/api/me")

        self.assertEqual(status, 401)

    def test_protected_route_accepts_token_from_login(self):
        status, body = self.call("GET", "/api/me", token=self.admin_token())

        self.assertEqual(status, 200)
        self.assertEqual(body, {"login": "admin", "role": "admin"})

    def test_protected_route_rejects_forged_token(self):
        token = self.admin_token()
        status, _ = self.call("GET", "/api/me", token=token[:-4] + "AAAA")

        self.assertEqual(status, 401)


class RegisterTests(ApiTestCase):
    def test_register_creates_a_user_account(self):
        login, _, token = self.create_user("reg")

        status, body = self.call("GET", "/api/me", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(body, {"login": login, "role": "user"})

    def test_register_ignores_requested_role(self):
        login = unique_login("role")
        status, body = self.call(
            "POST", "/api/register", json={"login": login, "password": TEST_PASSWORD, "role": "admin"}
        )
        self.assertEqual(status, 201)
        type(self)._created_user_ids.append(body["id"])

        self.assertEqual(body["role"], "user")

    def test_register_rejects_duplicate_login(self):
        status, body = self.call("POST", "/api/register", json={"login": "admin", "password": TEST_PASSWORD})

        self.assertEqual(status, 409)
        self.assertEqual(body, {"error": "login already taken"})

    def test_register_validates_input(self):
        cases = [
            {"login": "ab", "password": TEST_PASSWORD},
            {"login": "bad login!", "password": TEST_PASSWORD},
            {"login": unique_login(), "password": "short"},
            {"login": unique_login()},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                status, _ = self.call("POST", "/api/register", json=payload)
                self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
