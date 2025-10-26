import json
import unittest

from close_client.exceptions import CloseAPIError
from close_client.mcp_server import CloseToolset, ToolDispatcher


class _FakeLeads:
    def __init__(self):
        self.list_calls = []
        self.search_calls = []
        self.get_calls = []
        self.update_calls = []
        self.create_calls = []

    def list(self, *, filters=None, page_size=None):
        self.list_calls.append({"filters": filters, "page_size": page_size})
        return [{"id": "lead-1"}]

    def search(self, query, *, fields=None, limit=None, sort=None):
        self.search_calls.append(
            {"query": query, "fields": fields, "limit": limit, "sort": sort}
        )
        return {"data": [{"id": "lead-2"}]}

    def get(self, lead_id):
        self.get_calls.append(lead_id)
        return {"id": lead_id}

    def update(self, lead_id, payload):
        self.update_calls.append({"lead_id": lead_id, "payload": payload})
        return {"id": lead_id, **payload}

    def create(self, payload):
        self.create_calls.append(payload)
        return {"id": "created", **payload}


class _FakeActivities:
    def __init__(self):
        self.create_calls = []

    def create(self, activity_type, payload):
        self.create_calls.append({"activity_type": activity_type, "payload": payload})
        return {"id": "activity-1", "type": activity_type, **payload}


class _FakeCloseClient:
    def __init__(self):
        self.leads = _FakeLeads()
        self.activities = _FakeActivities()


class ToolDispatcherTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.fake_client = _FakeCloseClient()
        self.toolset = CloseToolset(self.fake_client)  # type: ignore[arg-type]
        self.dispatcher = ToolDispatcher(self.toolset)

    def test_list_leads_tool(self):
        result = self.dispatcher.execute("list_leads", {"filters": {"name": "Acme"}, "page_size": 5})

        self.assertTrue(result.success)
        payload = json.loads(result.content)
        self.assertEqual(payload["leads"][0]["id"], "lead-1")
        self.assertEqual(self.fake_client.leads.list_calls[0], {"filters": {"name": "Acme"}, "page_size": 5})

    def test_unknown_tool_returns_error(self):
        result = self.dispatcher.execute("missing_tool", {})

        self.assertFalse(result.success)
        payload = json.loads(result.content)
        self.assertIn("error", payload)

    def test_close_api_error_wrapped(self):
        def failing_tool(**kwargs):
            raise CloseAPIError("bad tool", status_code=400, error_type="BadRequest", response_json={"detail": "nope"})

        self.dispatcher._handlers["failing"] = failing_tool  # type: ignore[assignment]

        result = self.dispatcher.execute("failing", {})

        self.assertFalse(result.success)
        payload = json.loads(result.content)
        self.assertEqual(payload["status_code"], 400)
        self.assertEqual(payload["details"], {"detail": "nope"})


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
