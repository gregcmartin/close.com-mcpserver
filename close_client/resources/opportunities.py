"""Resource helper for Close opportunities."""

from __future__ import annotations

from typing import Any, Dict, Iterator, Optional

from ..client import JSON, Resource


class OpportunitiesResource(Resource):
    """Convenience wrapper around the `/opportunity/` endpoints."""

    def iterate(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> Iterator[JSON]:
        params = dict(filters or {})
        return self._paginate("GET", "opportunity/", params=params, page_size=page_size)

    def list(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> list[JSON]:
        return list(self.iterate(filters=filters, page_size=page_size))

    def get(self, opportunity_id: str) -> JSON:
        return self._request("GET", f"opportunity/{opportunity_id}/")

    def create(self, payload: Dict[str, Any]) -> JSON:
        return self._request("POST", "opportunity/", json_body=payload)

    def update(self, opportunity_id: str, payload: Dict[str, Any]) -> JSON:
        return self._request("PUT", f"opportunity/{opportunity_id}/", json_body=payload)

    def delete(self, opportunity_id: str) -> None:
        self._request("DELETE", f"opportunity/{opportunity_id}/")
