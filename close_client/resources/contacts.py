"""Resource helper for Close contacts."""

from __future__ import annotations

from typing import Any, Dict, Iterator, Optional

from ..client import JSON, Resource


class ContactsResource(Resource):
    """Convenience wrapper around the `/contact/` endpoints."""

    def iterate(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> Iterator[JSON]:
        params = dict(filters or {})
        return self._paginate("GET", "contact/", params=params, page_size=page_size)

    def list(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> list[JSON]:
        return list(self.iterate(filters=filters, page_size=page_size))

    def get(self, contact_id: str) -> JSON:
        return self._request("GET", f"contact/{contact_id}/")

    def create(self, payload: Dict[str, Any]) -> JSON:
        return self._request("POST", "contact/", json_body=payload)

    def update(self, contact_id: str, payload: Dict[str, Any]) -> JSON:
        return self._request("PUT", f"contact/{contact_id}/", json_body=payload)

    def delete(self, contact_id: str) -> None:
        self._request("DELETE", f"contact/{contact_id}/")
