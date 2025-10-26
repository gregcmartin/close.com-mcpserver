"""Resource helper for Close leads."""

from __future__ import annotations

from typing import Any, Dict, Iterator, Optional

from ..client import JSON, Resource


class LeadsResource(Resource):
    """Convenience wrapper around the `/lead/` endpoints."""

    def iterate(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> Iterator[JSON]:
        params = dict(filters or {})
        return self._paginate("GET", "lead/", params=params, page_size=page_size)

    def list(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> list[JSON]:
        return list(self.iterate(filters=filters, page_size=page_size))

    def get(self, lead_id: str) -> JSON:
        return self._request("GET", f"lead/{lead_id}/")

    def create(self, payload: Dict[str, Any]) -> JSON:
        return self._request("POST", "lead/", json_body=payload)

    def update(self, lead_id: str, payload: Dict[str, Any]) -> JSON:
        return self._request("PUT", f"lead/{lead_id}/", json_body=payload)

    def delete(self, lead_id: str) -> None:
        self._request("DELETE", f"lead/{lead_id}/")

    def search(
        self,
        query: str,
        *,
        fields: Optional[list[str]] = None,
        limit: Optional[int] = None,
        sort: Optional[str] = None,
    ) -> JSON:
        body: Dict[str, Any] = {"query": query}
        if fields:
            body["fields"] = fields
        if limit is not None:
            body["limit"] = limit
        if sort:
            body["sort"] = sort
        return self._request("POST", "lead/_search/", json_body=body)
