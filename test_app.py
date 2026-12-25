import unittest

from app import app
from agents.scout import is_internship_listing, parse_search_api_json, parse_webpage_html


class InternshipFinderAppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_all_main_pages_render(self):
        for path in ("/", "/tracker", "/sources", "/settings"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        response = self.client.get("/api/internships")
        internships = response.get_json()["internships"]
        if internships:
            outreach_id = internships[0]["id"]
            self.assertEqual(self.client.get(f"/outreach/{outreach_id}").status_code, 200)

    def test_internships_api_returns_json_shape(self):
        response = self.client.get("/api/internships")
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertIn("internships", payload)
        self.assertIn("stats", payload)

    def test_internship_filter_rejects_general_jobs(self):
        self.assertTrue(is_internship_listing({"title": "Python Engineering Intern"}))
        self.assertTrue(is_internship_listing({"title": "Graduate AI Engineer"}))
        self.assertFalse(is_internship_listing({"title": "Senior Python Developer"}))

    def test_internshala_page_is_normalized(self):
        html = """
        <div class="individual_internship">
          <h2><a class="job-title-href" href="/internship/detail/python-internship">Python Internship</a></h2>
          <p class="company-name">Pune AI Labs</p>
          <span class="location_names">Pune</span>
          <span class="stipend">₹15,000 /month</span>
          <span class="duration">3 Months</span>
        </div>
        """
        items = parse_webpage_html(html, "https://internshala.com/internships/", "Internshala")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Python Internship")
        self.assertEqual(items[0]["location"], "Pune")

    def test_invalid_status_is_rejected(self):
        response = self.client.post(
            "/api/internships/1/status",
            json={"status": "Invalid"},
        )
        self.assertEqual(response.status_code, 400)

    def test_jobicy_payload_is_normalized(self):
        payload = {
            "jobs": [
                {
                    "jobTitle": "Python Engineering Intern",
                    "companyName": "Example Robotics",
                    "jobGeo": "Remote",
                    "jobType": ["Internship"],
                    "jobExcerpt": "Build Flask APIs.",
                    "url": "https://example.com/jobs/python-intern",
                    "pubDate": "2026-12-25",
                }
            ]
        }
        items = parse_search_api_json(payload, "Jobicy Test")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Python Engineering Intern")
        self.assertEqual(items[0]["company"], "Example Robotics")


if __name__ == "__main__":
    unittest.main()
