import unittest

from app import app


class HealthEndpointTests(unittest.TestCase):
    def test_health_returns_ok_json(self):
        with app.test_client() as client:
            response = client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(response.get_json(), {"status": "ok"})
