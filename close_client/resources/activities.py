"""Resource helper for Close activities (calls, emails, notes, etc.)."""

from __future__ import annotations

from typing import Any, Dict, Iterator, Optional

from ..client import JSON, Resource


class ActivitiesResource(Resource):
    """Convenience wrapper around the `/activity/` endpoints."""

    def iterate(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> Iterator[JSON]:
        params = dict(filters or {})
        return self._paginate("GET", "activity/", params=params, page_size=page_size)

    def list(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> list[JSON]:
        return list(self.iterate(filters=filters, page_size=page_size))

    def get(self, activity_id: str) -> JSON:
        return self._request("GET", f"activity/{activity_id}/")

    def create(self, activity_type: str, payload: Dict[str, Any]) -> JSON:
        """Create an activity of the given type (e.g. 'call', 'note', 'email')."""

        path = f"activity/{activity_type.strip('/')}/"
        return self._request("POST", path, json_body=payload)

    def log_call(self, payload: Dict[str, Any]) -> JSON:
        return self.create("call", payload)

    def log_email(self, payload: Dict[str, Any]) -> JSON:
        return self.create("email", payload)

    def log_note(self, payload: Dict[str, Any]) -> JSON:
        return self.create("note", payload)
