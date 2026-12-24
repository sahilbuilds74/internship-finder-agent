import unittest

from app import app


class InternshipFinderAppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_all_main_pages_render(self):
        for path in ("/", "/tracker", "/sources", "/outreach/1", "/settings"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_internships_api_returns_seeded_data(self):
        response = self.client.get("/api/internships")
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertGreater(payload["count"], 0)

    def test_invalid_status_is_rejected(self):
        response = self.client.post(
            "/api/internships/1/status",
            json={"status": "Invalid"},
        )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
