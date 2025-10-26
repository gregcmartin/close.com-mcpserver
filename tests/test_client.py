import json
import unittest
from typing import Any, Dict, List, Optional

from close_client import CloseClient
from close_client.exceptions import CloseAPIError, CloseRateLimitError


class FakeResponse:
    def __init__(
        self,
        status_code: int,
        payload: Optional[Dict[str, Any]] = None,
        *,
        headers: Optional[Dict[str, str]] = None,
        reason: str = "",
    ) -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = headers or {"Content-Type": "application/json"}
        self.reason = reason or "Reason"
        self.content = json.dumps(self._payload).encode("utf-8") if self._payload else b""

    def json(self) -> Dict[str, Any]:
        return self._payload

    def iter_content(self, chunk_size=None):
        yield self.content


class FakeSession:
    def __init__(self, responses: List[FakeResponse]) -> None:
        self._responses = responses
        self.requests: List[Dict[str, Any]] = []

    def request(self, method, url, **kwargs):
        self.requests.append(
            {"method": method, "url": url, "params": kwargs.get("params"), "headers": kwargs.get("headers")}
        )
        if not self._responses:
            raise AssertionError("No fake responses left to return")
        return self._responses.pop(0)

    def close(self):
        pass


class CloseClientTestCase(unittest.TestCase):
    def test_request_adds_auth_header(self):
        fake_session = FakeSession([FakeResponse(200, {})])
        client = CloseClient("api-key", session=fake_session, max_retries=0)

        client.request("GET", "lead/")

        self.assertTrue(fake_session.requests)
        headers = fake_session.requests[0]["headers"]
        self.assertIn("Authorization", headers)
        self.assertTrue(headers["Authorization"].startswith("Basic "))

    def test_paginate_iterates_through_pages(self):
        first_payload = {
            "data": [{"id": "1"}, {"id": "2"}],
            "has_more": True,
            "next": "https://api.close.com/api/v1/lead/?_cursor=cursor-token",
        }
        second_payload = {"data": [{"id": "3"}], "has_more": False}
        fake_session = FakeSession([FakeResponse(200, first_payload), FakeResponse(200, second_payload)])
        client = CloseClient("api-key", session=fake_session, max_retries=0)

        items = list(client.paginate("GET", "lead/"))

        self.assertEqual([item["id"] for item in items], ["1", "2", "3"])

    def test_client_raises_api_error(self):
        fake_session = FakeSession([FakeResponse(400, {"error": "Bad Request"})])
        client = CloseClient("api-key", session=fake_session, max_retries=0)

        with self.assertRaises(CloseAPIError) as ctx:
            client.request("GET", "lead/")

        self.assertEqual(ctx.exception.status_code, 400)

    def test_client_raises_rate_limit_error(self):
        fake_session = FakeSession(
            [FakeResponse(429, {"error": "Rate Limit"}, headers={"Content-Type": "application/json", "Retry-After": "2"})]
        )
        client = CloseClient("api-key", session=fake_session, max_retries=0)

        with self.assertRaises(CloseRateLimitError) as ctx:
            client.request("GET", "lead/")

        self.assertEqual(ctx.exception.retry_after, 2.0)

    def test_resource_helper_calls_correct_endpoint(self):
        fake_session = FakeSession([FakeResponse(200, {"data": []})])
        client = CloseClient("api-key", session=fake_session, max_retries=0)

        client.leads.list()

        self.assertEqual(fake_session.requests[0]["url"], "https://api.close.com/api/v1/lead/")


if __name__ == "__main__":
    unittest.main()
