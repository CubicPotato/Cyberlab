import unittest

from helpers import ADMIN, TEST_PASSWORD, ApiTestCase


class HealthTests(ApiTestCase):
    def test_health_reports_database_ok(self):
        status, body = self.call("GET", "/api/health")

        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "ok", "database": "ok"})

    def test_unknown_route_returns_json_404(self):
        status, body = self.call("GET", "/api/does-not-exist")

        self.assertEqual(status, 404)
        self.assertEqual(body, {"error": "not found"})


class ProductTests(ApiTestCase):
    def test_catalog_is_public_and_seeded(self):
        status, body = self.call("GET", "/api/products")

        self.assertEqual(status, 200)
        self.assertGreater(len(body["items"]), 0)

    def test_search_filters_products(self):
        status, body = self.call("GET", "/api/products", params={"q": "clavier"})

        self.assertEqual(status, 200)
        self.assertTrue(body["items"])
        for product in body["items"]:
            text = f"{product['name']} {product['description']}".lower()
            self.assertIn("clavier", text)

    def test_search_treats_wildcards_literally(self):
        # % et _ ne sont pas des jokers : seuls les produits contenant ce caractère sortent
        for query in ("%", "_"):
            with self.subTest(query=query):
                status, body = self.call("GET", "/api/products", params={"q": query})

                self.assertEqual(status, 200)
                for product in body["items"]:
                    self.assertIn(query, f"{product['name']} {product['description']}")

    def test_unknown_product_returns_404(self):
        status, _ = self.call("GET", "/api/products/999999")

        self.assertEqual(status, 404)

    def test_only_admin_can_create_products(self):
        payload = {"name": "Produit de test", "price": 10, "stock": 1}
        _, _, user_token = self.create_user("prod")

        self.assertEqual(self.call("POST", "/api/products", json=payload)[0], 401)
        self.assertEqual(self.call("POST", "/api/products", json=payload, token=user_token)[0], 403)

        status, product = self.call("POST", "/api/products", json=payload, auth=ADMIN)
        self.assertEqual(status, 201)
        self.assertEqual(product["name"], "Produit de test")

        self.assertEqual(self.call("DELETE", f"/api/products/{product['id']}", auth=ADMIN)[0], 204)
        self.assertEqual(self.call("GET", f"/api/products/{product['id']}")[0], 404)

    def test_create_product_validates_input(self):
        cases = [
            {"price": 10},
            {"name": "x", "price": -1},
            {"name": "x", "price": "10"},
            {"name": "x", "price": 10, "stock": 1.5},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                status, _ = self.call("POST", "/api/products", json=payload, auth=ADMIN)
                self.assertEqual(status, 400)


class NoteTests(ApiTestCase):
    def test_user_creates_and_lists_own_notes(self):
        _, _, token = self.create_user("notes")

        status, note = self.call("POST", "/api/notes", json={"title": "Ma note", "content": "abc"}, token=token)
        self.assertEqual(status, 201)

        status, body = self.call("GET", "/api/notes", token=token)
        self.assertEqual(status, 200)
        self.assertEqual([item["id"] for item in body["items"]], [note["id"]])

    def test_user_cannot_read_or_delete_someone_elses_note(self):
        owner_login, _, owner_token = self.create_user("owner")
        _, _, other_token = self.create_user("other")
        _, note = self.call("POST", "/api/notes", json={"title": "Privée"}, token=owner_token)

        self.assertEqual(self.call("GET", f"/api/notes/{note['id']}", token=other_token)[0], 404)
        self.assertEqual(self.call("DELETE", f"/api/notes/{note['id']}", token=other_token)[0], 404)

        status, body = self.call("GET", f"/api/notes/{note['id']}", auth=ADMIN)
        self.assertEqual(status, 200)
        self.assertEqual(body["owner"], owner_login)

    def test_owner_deletes_note(self):
        _, _, token = self.create_user("del")
        _, note = self.call("POST", "/api/notes", json={"title": "À jeter"}, token=token)

        self.assertEqual(self.call("DELETE", f"/api/notes/{note['id']}", token=token)[0], 204)
        self.assertEqual(self.call("GET", f"/api/notes/{note['id']}", token=token)[0], 404)

    def test_note_requires_a_title(self):
        _, _, token = self.create_user("title")

        self.assertEqual(self.call("POST", "/api/notes", json={"content": "x"}, token=token)[0], 400)


class AdminTests(ApiTestCase):
    def test_admin_routes_are_forbidden_to_users(self):
        _, user_id, token = self.create_user("plain")

        self.assertEqual(self.call("GET", "/api/admin/users", token=token)[0], 403)
        self.assertEqual(self.call("DELETE", f"/api/admin/users/{user_id}", token=token)[0], 403)

    def test_admin_lists_users(self):
        status, body = self.call("GET", "/api/admin/users", auth=ADMIN)

        self.assertEqual(status, 200)
        self.assertIn("admin", [user["login"] for user in body["items"]])
        self.assertNotIn("password", body["items"][0])

    def test_admin_changes_role(self):
        _, user_id, token = self.create_user("promo")

        status, body = self.call("PATCH", f"/api/admin/users/{user_id}", json={"role": "admin"}, auth=ADMIN)
        self.assertEqual(status, 200)
        self.assertEqual(self.call("GET", "/api/me", token=token)[1]["role"], "admin")

        status, _ = self.call("PATCH", f"/api/admin/users/{user_id}", json={"role": "root"}, auth=ADMIN)
        self.assertEqual(status, 400)

    def test_admin_cannot_change_own_role_or_delete_self(self):
        _, me = self.call("GET", "/api/admin/users", auth=ADMIN)
        admin_id = next(user["id"] for user in me["items"] if user["login"] == "admin")

        self.assertEqual(
            self.call("PATCH", f"/api/admin/users/{admin_id}", json={"role": "user"}, auth=ADMIN)[0], 400
        )
        self.assertEqual(self.call("DELETE", f"/api/admin/users/{admin_id}", auth=ADMIN)[0], 400)

    def test_deleted_user_can_no_longer_log_in(self):
        login, user_id, _ = self.create_user("gone")

        self.assertEqual(self.call("DELETE", f"/api/admin/users/{user_id}", auth=ADMIN)[0], 204)
        status, _ = self.call("POST", "/api/login", json={"login": login, "password": TEST_PASSWORD})
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
