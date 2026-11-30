"""Checks for the model API that do not need internet or the camera model."""

import http.client
import json
import threading
import unittest

from floodfront_api.__main__ import FloodFrontApi

TOKEN = "unit-test-token-0123456789"


class ApiAccess(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = FloodFrontApi(("127.0.0.1", 0), TOKEN)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, method, path, body=None, token=TOKEN):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read() or b"{}"), response.getheader("Access-Control-Allow-Origin")

    def test_token_required(self):
        self.assertEqual(self.call("GET", "/v1/health", token=None)[0], 401)
        self.assertEqual(self.call("GET", "/v1/health", token="wrong")[0], 401)

    def test_health_has_no_cors(self):
        status, payload, cors = self.call("GET", "/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["flood_model_status"], "no_historical_model_configured")
        self.assertIsNone(cors)

    def test_review_validates_sites(self):
        self.assertEqual(self.call("POST", "/v1/review", {"sites": []})[0], 400)
        site = {"site_id": "a", "latitude": 17.4, "longitude": 78.4}
        self.assertEqual(self.call("POST", "/v1/review", {"sites": [site, site]})[0], 400)

    def test_frame_rejects_stale_or_missing_input(self):
        self.assertEqual(self.call("POST", "/v1/frame", {"captured_at": "2020-01-01T00:00:00+00:00"})[0], 400)
        self.server.last_frame = 0.0  # every frame request counts toward the 2-per-second limit
        status, payload, _ = self.call("POST", "/v1/frame", {"site_id": "a", "captured_at": "2020-01-01T00:00:00+00:00"})
        self.assertEqual(status, 400)
        self.assertIn("15 minutes", payload["error"])


if __name__ == "__main__":
    unittest.main()
