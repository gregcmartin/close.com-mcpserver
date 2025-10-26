"""Resource helper for Close tasks."""

from __future__ import annotations

from typing import Any, Dict, Iterator, Optional

from ..client import JSON, Resource


class TasksResource(Resource):
    """Convenience wrapper around the `/task/` endpoints."""

    def iterate(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> Iterator[JSON]:
        params = dict(filters or {})
        return self._paginate("GET", "task/", params=params, page_size=page_size)

    def list(
        self,
        *,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> list[JSON]:
        return list(self.iterate(filters=filters, page_size=page_size))

    def get(self, task_id: str) -> JSON:
        return self._request("GET", f"task/{task_id}/")

    def create(self, payload: Dict[str, Any]) -> JSON:
        return self._request("POST", "task/", json_body=payload)

    def update(self, task_id: str, payload: Dict[str, Any]) -> JSON:
        return self._request("PUT", f"task/{task_id}/", json_body=payload)

    def delete(self, task_id: str) -> None:
        self._request("DELETE", f"task/{task_id}/")

    def complete(self, task_id: str) -> JSON:
        return self.update(task_id, {"is_complete": True})

    def reopen(self, task_id: str) -> JSON:
        return self.update(task_id, {"is_complete": False})
