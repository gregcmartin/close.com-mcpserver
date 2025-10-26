"""HTTP core for the Close API client."""

from __future__ import annotations

import base64
import json
from typing import TYPE_CHECKING, Any, Dict, Iterator, MutableMapping, Optional, Tuple, Union
from urllib.parse import parse_qsl, urljoin, urlparse

import requests
from requests import Response, Session

try:
    from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential
except ImportError:  # pragma: no cover - environment without tenacity
    retry = None  # type: ignore[assignment]
    retry_if_exception_type = None  # type: ignore[assignment]
    stop_after_attempt = None  # type: ignore[assignment]
    wait_exponential = None  # type: ignore[assignment]

from .exceptions import CloseAPIError, CloseRateLimitError

DEFAULT_BASE_URL = "https://api.close.com/api/v1/"
DEFAULT_TIMEOUT = 30

JSON = MutableMapping[str, Any]
Params = MutableMapping[str, Any]

if TYPE_CHECKING:
    from .resources import (
        ActivitiesResource,
        ContactsResource,
        LeadsResource,
        OpportunitiesResource,
        TasksResource,
    )


class _RetryableHTTPError(Exception):
    """Internal helper to trigger tenacity retries."""

    def __init__(self, response: Response) -> None:
        self.response = response
        super().__init__(f"Retryable HTTP error {response.status_code}")


class CloseClient:
    """Close API client with convenience helpers for authenticated requests."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: Union[int, float] = DEFAULT_TIMEOUT,
        session: Optional[Session] = None,
        max_retries: int = 3,
    ) -> None:
        if not api_key:
            raise ValueError("api_key is required")

        self.base_url = self._normalise_base_url(base_url)
        self.api_key = api_key
        self.timeout = timeout
        self._session = session or requests.Session()
        self._max_retries = max(0, int(max_retries))
        self._leads_resource: Optional["LeadsResource"] = None
        self._contacts_resource: Optional["ContactsResource"] = None
        self._opportunities_resource: Optional["OpportunitiesResource"] = None
        self._activities_resource: Optional["ActivitiesResource"] = None
        self._tasks_resource: Optional["TasksResource"] = None

    def __enter__(self) -> "CloseClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # pragma: no cover - trivial
        self.close()

    def close(self) -> None:
        """Close the underlying session."""
        self._session.close()

    @property
    def leads(self) -> "LeadsResource":
        from .resources import LeadsResource

        if self._leads_resource is None:
            self._leads_resource = LeadsResource(self)
        return self._leads_resource

    @property
    def contacts(self) -> "ContactsResource":
        from .resources import ContactsResource

        if self._contacts_resource is None:
            self._contacts_resource = ContactsResource(self)
        return self._contacts_resource

    @property
    def opportunities(self) -> "OpportunitiesResource":
        from .resources import OpportunitiesResource

        if self._opportunities_resource is None:
            self._opportunities_resource = OpportunitiesResource(self)
        return self._opportunities_resource

    @property
    def activities(self) -> "ActivitiesResource":
        from .resources import ActivitiesResource

        if self._activities_resource is None:
            self._activities_resource = ActivitiesResource(self)
        return self._activities_resource

    @property
    def tasks(self) -> "TasksResource":
        from .resources import TasksResource

        if self._tasks_resource is None:
            self._tasks_resource = TasksResource(self)
        return self._tasks_resource

    @staticmethod
    def _normalise_base_url(base_url: str) -> str:
        if not base_url.endswith("/"):
            base_url = f"{base_url}/"
        return base_url

    def _auth_header(self) -> str:
        token = f"{self.api_key}:".encode("utf-8")
        return f"Basic {base64.b64encode(token).decode('ascii')}"

    def _build_headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers: Dict[str, str] = {
            "Authorization": self._auth_header(),
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "close-api-client/0.1.0",
        }
        if extra:
            headers.update(extra)
        return headers

    def _prepare_url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return urljoin(self.base_url, path.lstrip("/"))

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Params] = None,
        json_body: Optional[JSON] = None,
        data: Optional[Union[str, bytes]] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: Optional[Union[int, float]] = None,
        stream: bool = False,
    ) -> Any:
        """Perform an HTTP request and return decoded JSON by default."""

        req_headers = self._build_headers(headers)
        url = self._prepare_url(path)

        response = self._perform_request(
            method,
            url,
            params=params,
            json_body=json_body,
            data=data,
            headers=req_headers,
            timeout=timeout or self.timeout,
            stream=stream,
        )

        if stream:
            return response.iter_content(chunk_size=None)

        return self._decode_response(response)

    def _perform_request(
        self,
        method: str,
        url: str,
        *,
        params: Optional[Params],
        json_body: Optional[JSON],
        data: Optional[Union[str, bytes]],
        headers: Dict[str, str],
        timeout: Union[int, float],
        stream: bool,
    ) -> Response:
        session_method = self._session.request

        if self._max_retries and retry:

            @retry(
                reraise=True,
                stop=stop_after_attempt(self._max_retries),
                wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
                retry=retry_if_exception_type(_RetryableHTTPError),
            )
            def _do_request() -> Response:
                resp = session_method(
                    method.upper(),
                    url,
                    params=params,
                    json=json_body,
                    data=data,
                    headers=headers,
                    timeout=timeout,
                    stream=stream,
                )
                if resp.status_code >= 500:
                    raise _RetryableHTTPError(resp)
                return resp

            try:
                response = _do_request()
            except _RetryableHTTPError as exc:
                # If retries exceeded we still want to surface the response payload
                return exc.response
        else:
            response = session_method(
                method.upper(),
                url,
                params=params,
                json=json_body,
                data=data,
                headers=headers,
                timeout=timeout,
                stream=stream,
            )

        self._raise_for_status(response)
        return response

    def paginate(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Params] = None,
        json_body: Optional[JSON] = None,
        headers: Optional[Dict[str, str]] = None,
        page_size: Optional[int] = None,
    ) -> Iterator[JSON]:
        """Iterate through paginated API responses."""

        current_params: Dict[str, Any] = dict(params or {})
        if page_size is not None:
            current_params["_limit"] = page_size

        next_path = path
        while True:
            payload = self.request(
                method,
                next_path,
                params=current_params,
                json_body=json_body,
                headers=headers,
            )

            if isinstance(payload, dict) and "data" in payload:
                items = payload.get("data") or []
                for item in items:
                    yield item

                has_more = payload.get("has_more")
                next_cursor = payload.get("next")
                if not has_more or not next_cursor:
                    break

                next_path, current_params = self._parse_next_cursor(next_cursor)
                # Preserve server-driven filters besides cursor
                if page_size is not None and "_limit" not in current_params:
                    current_params["_limit"] = page_size
            else:
                # Non-standard payload, just yield and finish
                if isinstance(payload, list):
                    for item in payload:
                        yield item
                break

    def _parse_next_cursor(self, next_value: str) -> Tuple[str, Dict[str, Any]]:
        parsed = urlparse(next_value)
        path = parsed.path
        params = dict(parse_qsl(parsed.query))
        if not path:
            # Some responses may only return a cursor query param
            path = ""
        return path, params

    def _decode_response(self, response: Response) -> Any:
        if not response.content:
            return None

        content_type = response.headers.get("Content-Type", "")
        if "application/json" in content_type:
            try:
                return response.json()
            except json.JSONDecodeError as exc:
                raise CloseAPIError(
                    f"Failed to decode JSON response: {exc}",
                    status_code=response.status_code,
                ) from exc

        return response.content

    def _raise_for_status(self, response: Response) -> None:
        if 200 <= response.status_code < 300:
            return

        retry_after = response.headers.get("Retry-After")
        payload: Dict[str, Any] = {}
        message = response.reason or f"HTTP {response.status_code}"
        error_type: Optional[str] = None

        try:
            payload = response.json()
            if isinstance(payload, dict):
                message = payload.get("error") or payload.get("message") or message
                error_type = payload.get("type")
        except json.JSONDecodeError:
            payload = {}

        if response.status_code == 429:
            retry_after_value: Optional[float] = None
            if retry_after:
                try:
                    retry_after_value = float(retry_after)
                except ValueError:
                    retry_after_value = None
            raise CloseRateLimitError(
                message=message,
                status_code=response.status_code,
                error_type=error_type,
                response_json=payload,
                retry_after=retry_after_value,
            )

        raise CloseAPIError(
            message,
            status_code=response.status_code,
            error_type=error_type,
            response_json=payload,
        )


class Resource:
    """Base resource class used by resource-specific helpers."""

    def __init__(self, client: CloseClient) -> None:
        self._client = client

    @property
    def client(self) -> CloseClient:
        return self._client

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        return self._client.request(method, path, **kwargs)

    def _paginate(self, method: str, path: str, **kwargs: Any) -> Iterator[JSON]:
        return self._client.paginate(method, path, **kwargs)
