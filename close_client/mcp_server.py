"""
CLI-focused Model Context Protocol (MCP) server that bridges Claude Sonnet and the
Close CRM API.

This module wires the existing :class:`close_client.client.CloseClient` together with
Anthropic's Claude tool-use API so that an MCP-compatible client can ask questions,
read data, and push updates to Close through natural language prompts.

The server speaks MCP over stdio/CLI, which makes it easy to embed inside other
automation or run it directly from a terminal session.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, MutableMapping, Optional, Protocol

from .client import CloseClient
from .exceptions import CloseAPIError

logger = logging.getLogger(__name__)

DEFAULT_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514")
DEFAULT_MAX_OUTPUT_TOKENS = 2048

try:
    import anthropic
    from anthropic import APIConnectionError, APIError, APIStatusError
except ImportError:  # pragma: no cover - optional dependency
    anthropic = None  # type: ignore[assignment]
    APIConnectionError = APIStatusError = APIError = Exception  # type: ignore[assignment]


class ClaudeClient(Protocol):
    """Protocol for the Anthropic Messages client we expect."""

    def create(
        self,
        *,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        system: str,
        model: str,
        max_output_tokens: int,
    ) -> Any:
        ...


class AnthropicClaudeClient:
    """Thin wrapper around :mod:`anthropic` for dependency injection and testing."""

    def __init__(self, api_key: str) -> None:
        if anthropic is None:  # pragma: no cover - requires extra dependency
            raise RuntimeError(
                "The 'anthropic' package is required to run the MCP server. "
                "Install it via 'pip install anthropic'."
            )

        self._client = anthropic.Anthropic(api_key=api_key)

    def create(
        self,
        *,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        system: str,
        model: str,
        max_output_tokens: int,
    ) -> Any:
        return self._client.messages.create(
            messages=messages,
            tools=tools,
            system=system,
            model=model,
            max_tokens=max_output_tokens,  # Anthropic API uses max_tokens
        )


def _default_system_prompt() -> str:
    return (
        "You are Claude Sonnet 4.5 acting as an MCP server that manages a user's Close CRM workspace. "
        "Use the provided tools to fetch or mutate data instead of inventing answers. "
        "Summaries must mention the key Close entities touched. "
        "Prefer minimal changes, confirm destructive actions before executing them, "
        "and surface any API error messages directly."
    )


def build_tools_spec() -> List[Dict[str, Any]]:
    """Describe the Close operations we expose to the model."""

    return [
        # Lead Management
        {
            "name": "list_leads",
            "description": "List Close leads using optional filters that mirror Close's REST API parameters.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "filters": {
                        "type": "object",
                        "description": "Dictionary of Close filter parameters, e.g. {'name': 'Acme'} or {'city': 'Berlin'}.",
                    },
                    "page_size": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 200,
                        "description": "Maximum number of leads to return (maps to _limit).",
                    },
                },
            },
        },
        {
            "name": "get_lead",
            "description": "Fetch a single Close lead by its ID.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "lead_id": {"type": "string", "description": "Close lead identifier"},
                },
                "required": ["lead_id"],
            },
        },
        {
            "name": "create_lead",
            "description": "Create a new Close lead with the given payload.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "payload": {
                        "type": "object",
                        "description": "Lead creation payload matching Close's POST /lead/ schema.",
                    }
                },
                "required": ["payload"],
            },
        },
        {
            "name": "update_lead",
            "description": "Update fields on an existing Close lead.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "lead_id": {"type": "string", "description": "Close lead identifier"},
                    "payload": {
                        "type": "object",
                        "description": "Partial lead payload to send to Close's PUT /lead/{id}/ endpoint.",
                    },
                },
                "required": ["lead_id", "payload"],
            },
        },
        {
            "name": "delete_lead",
            "description": "Delete a Close lead by its ID.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "lead_id": {"type": "string", "description": "Close lead identifier"},
                },
                "required": ["lead_id"],
            },
        },
        # Opportunity Management
        {
            "name": "list_opportunities",
            "description": "List Close opportunities using optional filters.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "filters": {
                        "type": "object",
                        "description": "Dictionary of Close filter parameters.",
                    },
                    "page_size": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 200,
                        "description": "Maximum number of opportunities to return.",
                    },
                },
            },
        },
        {
            "name": "get_opportunity",
            "description": "Fetch a single Close opportunity by its ID.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "opportunity_id": {"type": "string", "description": "Close opportunity identifier"},
                },
                "required": ["opportunity_id"],
            },
        },
        {
            "name": "create_opportunity",
            "description": "Create a new Close opportunity.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "payload": {
                        "type": "object",
                        "description": "Opportunity creation payload matching Close's POST /opportunity/ schema.",
                    }
                },
                "required": ["payload"],
            },
        },
        {
            "name": "update_opportunity",
            "description": "Update fields on an existing Close opportunity.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "opportunity_id": {"type": "string", "description": "Close opportunity identifier"},
                    "payload": {
                        "type": "object",
                        "description": "Partial opportunity payload to send to Close's PUT /opportunity/{id}/ endpoint.",
                    },
                },
                "required": ["opportunity_id", "payload"],
            },
        },
        {
            "name": "delete_opportunity",
            "description": "Delete a Close opportunity by its ID.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "opportunity_id": {"type": "string", "description": "Close opportunity identifier"},
                },
                "required": ["opportunity_id"],
            },
        },
        # Contact Management
        {
            "name": "list_contacts",
            "description": "List Close contacts using optional filters.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "filters": {
                        "type": "object",
                        "description": "Dictionary of Close filter parameters.",
                    },
                    "page_size": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 200,
                        "description": "Maximum number of contacts to return.",
                    },
                },
            },
        },
        {
            "name": "get_contact",
            "description": "Fetch a single Close contact by its ID.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "contact_id": {"type": "string", "description": "Close contact identifier"},
                },
                "required": ["contact_id"],
            },
        },
        {
            "name": "create_contact",
            "description": "Create a new Close contact.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "payload": {
                        "type": "object",
                        "description": "Contact creation payload matching Close's POST /contact/ schema.",
                    }
                },
                "required": ["payload"],
            },
        },
        {
            "name": "update_contact",
            "description": "Update fields on an existing Close contact.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "contact_id": {"type": "string", "description": "Close contact identifier"},
                    "payload": {
                        "type": "object",
                        "description": "Partial contact payload to send to Close's PUT /contact/{id}/ endpoint.",
                    },
                },
                "required": ["contact_id", "payload"],
            },
        },
        {
            "name": "delete_contact",
            "description": "Delete a Close contact by its ID.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "contact_id": {"type": "string", "description": "Close contact identifier"},
                },
                "required": ["contact_id"],
            },
        },
        # Task Management
        {
            "name": "list_tasks",
            "description": "List Close tasks using optional filters.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "filters": {
                        "type": "object",
                        "description": "Dictionary of Close filter parameters.",
                    },
                    "page_size": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 200,
                        "description": "Maximum number of tasks to return.",
                    },
                },
            },
        },
        {
            "name": "get_task",
            "description": "Fetch a single Close task by its ID.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "Close task identifier"},
                },
                "required": ["task_id"],
            },
        },
        {
            "name": "create_task",
            "description": "Create a new Close task.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "payload": {
                        "type": "object",
                        "description": "Task creation payload matching Close's POST /task/ schema.",
                    }
                },
                "required": ["payload"],
            },
        },
        {
            "name": "update_task",
            "description": "Update fields on an existing Close task.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "Close task identifier"},
                    "payload": {
                        "type": "object",
                        "description": "Partial task payload to send to Close's PUT /task/{id}/ endpoint.",
                    },
                },
                "required": ["task_id", "payload"],
            },
        },
        {
            "name": "delete_task",
            "description": "Delete a Close task by its ID.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "Close task identifier"},
                },
                "required": ["task_id"],
            },
        },
        {
            "name": "complete_task",
            "description": "Mark a Close task as complete.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "Close task identifier"},
                },
                "required": ["task_id"],
            },
        },
        {
            "name": "reopen_task",
            "description": "Reopen a completed Close task.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "Close task identifier"},
                },
                "required": ["task_id"],
            },
        },
        # Activity Management
        {
            "name": "log_activity",
            "description": "Log a Close activity such as a call, note, or email.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "activity_type": {
                        "type": "string",
                        "enum": ["call", "note", "email"],
                        "description": "Close activity type.",
                    },
                    "payload": {
                        "type": "object",
                        "description": "Activity payload matching Close's activity schema.",
                    },
                },
                "required": ["activity_type", "payload"],
            },
        },
    ]


@dataclass
class ToolExecutionResult:
    """Container for tool responses sent back to Claude."""

    success: bool
    content: str


class CloseToolset:
    """Concrete implementations of Close-facing tools."""

    def __init__(self, client: CloseClient) -> None:
        self._client = client

    # Lead Management
    def list_leads(self, *, filters: Optional[Dict[str, Any]] = None, page_size: Optional[int] = None) -> Any:
        leads = self._client.leads.list(filters=filters, page_size=page_size)
        return {"leads": leads}

    def get_lead(self, *, lead_id: str) -> Any:
        return self._client.leads.get(lead_id)

    def create_lead(self, *, payload: Dict[str, Any]) -> Any:
        created = self._client.leads.create(payload)
        return created

    def update_lead(self, *, lead_id: str, payload: Dict[str, Any]) -> Any:
        updated = self._client.leads.update(lead_id, payload)
        return updated

    def delete_lead(self, *, lead_id: str) -> Any:
        self._client.leads.delete(lead_id)
        return {"success": True, "message": f"Lead {lead_id} deleted successfully"}

    # Opportunity Management
    def list_opportunities(self, *, filters: Optional[Dict[str, Any]] = None, page_size: Optional[int] = None) -> Any:
        opportunities = self._client.opportunities.list(filters=filters, page_size=page_size)
        return {"opportunities": opportunities}

    def get_opportunity(self, *, opportunity_id: str) -> Any:
        return self._client.opportunities.get(opportunity_id)

    def create_opportunity(self, *, payload: Dict[str, Any]) -> Any:
        created = self._client.opportunities.create(payload)
        return created

    def update_opportunity(self, *, opportunity_id: str, payload: Dict[str, Any]) -> Any:
        updated = self._client.opportunities.update(opportunity_id, payload)
        return updated

    def delete_opportunity(self, *, opportunity_id: str) -> Any:
        self._client.opportunities.delete(opportunity_id)
        return {"success": True, "message": f"Opportunity {opportunity_id} deleted successfully"}

    # Contact Management
    def list_contacts(self, *, filters: Optional[Dict[str, Any]] = None, page_size: Optional[int] = None) -> Any:
        contacts = self._client.contacts.list(filters=filters, page_size=page_size)
        return {"contacts": contacts}

    def get_contact(self, *, contact_id: str) -> Any:
        return self._client.contacts.get(contact_id)

    def create_contact(self, *, payload: Dict[str, Any]) -> Any:
        created = self._client.contacts.create(payload)
        return created

    def update_contact(self, *, contact_id: str, payload: Dict[str, Any]) -> Any:
        updated = self._client.contacts.update(contact_id, payload)
        return updated

    def delete_contact(self, *, contact_id: str) -> Any:
        self._client.contacts.delete(contact_id)
        return {"success": True, "message": f"Contact {contact_id} deleted successfully"}

    # Task Management
    def list_tasks(self, *, filters: Optional[Dict[str, Any]] = None, page_size: Optional[int] = None) -> Any:
        tasks = self._client.tasks.list(filters=filters, page_size=page_size)
        return {"tasks": tasks}

    def get_task(self, *, task_id: str) -> Any:
        return self._client.tasks.get(task_id)

    def create_task(self, *, payload: Dict[str, Any]) -> Any:
        created = self._client.tasks.create(payload)
        return created

    def update_task(self, *, task_id: str, payload: Dict[str, Any]) -> Any:
        updated = self._client.tasks.update(task_id, payload)
        return updated

    def delete_task(self, *, task_id: str) -> Any:
        self._client.tasks.delete(task_id)
        return {"success": True, "message": f"Task {task_id} deleted successfully"}

    def complete_task(self, *, task_id: str) -> Any:
        completed = self._client.tasks.complete(task_id)
        return completed

    def reopen_task(self, *, task_id: str) -> Any:
        reopened = self._client.tasks.reopen(task_id)
        return reopened

    # Activity Management
    def log_activity(self, *, activity_type: str, payload: Dict[str, Any]) -> Any:
        normalized_type = activity_type.strip().lower()
        if normalized_type not in {"call", "note", "email"}:
            raise ValueError(f"Unsupported activity type '{activity_type}'.")
        return self._client.activities.create(normalized_type, payload)


class ToolDispatcher:
    """Thin dispatcher that safely routes tool calls to the toolkit."""

    def __init__(self, toolkit: CloseToolset) -> None:
        self._toolkit = toolkit
        self._handlers: Dict[str, Callable[..., Any]] = {
            # Lead Management
            "list_leads": toolkit.list_leads,
            "get_lead": toolkit.get_lead,
            "create_lead": toolkit.create_lead,
            "update_lead": toolkit.update_lead,
            "delete_lead": toolkit.delete_lead,
            # Opportunity Management
            "list_opportunities": toolkit.list_opportunities,
            "get_opportunity": toolkit.get_opportunity,
            "create_opportunity": toolkit.create_opportunity,
            "update_opportunity": toolkit.update_opportunity,
            "delete_opportunity": toolkit.delete_opportunity,
            # Contact Management
            "list_contacts": toolkit.list_contacts,
            "get_contact": toolkit.get_contact,
            "create_contact": toolkit.create_contact,
            "update_contact": toolkit.update_contact,
            "delete_contact": toolkit.delete_contact,
            # Task Management
            "list_tasks": toolkit.list_tasks,
            "get_task": toolkit.get_task,
            "create_task": toolkit.create_task,
            "update_task": toolkit.update_task,
            "delete_task": toolkit.delete_task,
            "complete_task": toolkit.complete_task,
            "reopen_task": toolkit.reopen_task,
            # Activity Management
            "log_activity": toolkit.log_activity,
        }

    def execute(self, name: str, arguments: MutableMapping[str, Any]) -> ToolExecutionResult:
        handler = self._handlers.get(name)
        if handler is None:
            logger.error("Model attempted to call unknown tool '%s'.", name)
            return ToolExecutionResult(False, json.dumps({"error": f"Unknown tool '{name}'"}))

        try:
            logger.debug("Executing tool '%s' with arguments %s", name, arguments)
            result = handler(**arguments)
            return ToolExecutionResult(True, json.dumps(result, default=str))
        except CloseAPIError as exc:
            logger.exception("Close API error during tool '%s'.", name)
            return ToolExecutionResult(
                False,
                json.dumps(
                    {
                        "error": str(exc),
                        "status_code": exc.status_code,
                        "error_type": exc.error_type,
                        "details": exc.response_json,
                    },
                    default=str,
                ),
            )
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.exception("Unexpected failure in tool '%s'.", name)
            return ToolExecutionResult(False, json.dumps({"error": str(exc)}))


class CloseMCPServer:
    """Primary coordinator that mediates between Claude and Close tools."""

    def __init__(
        self,
        *,
        close_client: CloseClient,
        claude_client: ClaudeClient,
        model: str = DEFAULT_MODEL,
        max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
        system_prompt: Optional[str] = None,
    ) -> None:
        self._close_client = close_client
        self._claude_client = claude_client
        self._model = model
        self._max_output_tokens = max_output_tokens
        self._system_prompt = system_prompt or _default_system_prompt()
        self._messages: List[Dict[str, Any]] = []
        self._tools = build_tools_spec()
        self._dispatcher = ToolDispatcher(CloseToolset(close_client))

    def process_user_message(self, text: str) -> str:
        """Process a new user utterance and return Claude's final reply."""

        user_message = {"role": "user", "content": text}
        self._messages.append(user_message)

        while True:
            response = self._invoke_model()
            self._messages.append({"role": "assistant", "content": response.content})

            tool_blocks = [block for block in response.content if getattr(block, "type", None) == "tool_use"]

            if not tool_blocks:
                # Final answer arrived; return any assistant text chunks.
                return self._concat_text_blocks(response.content)

            for block in tool_blocks:
                result = self._dispatcher.execute(block.name, block.input)
                # Anthropic API now requires tool results to be in a user message
                tool_message = {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result.content,
                            "is_error": False if result.success else True,
                        }
                    ],
                }
                self._messages.append(tool_message)

    def _concat_text_blocks(self, content_blocks: Iterable[Any]) -> str:
        texts: List[str] = []
        for block in content_blocks:
            if getattr(block, "type", None) == "text":
                texts.append(block.text)
        return "".join(texts).strip()

    def _invoke_model(self) -> Any:
        try:
            return self._claude_client.create(
                messages=self._messages,
                tools=self._tools,
                system=self._system_prompt,
                model=self._model,
                max_output_tokens=self._max_output_tokens,
            )
        except (APIConnectionError, APIError, APIStatusError) as exc:  # pragma: no cover - depends on network usage
            logger.exception("Anthropic API failure")
            raise RuntimeError(f"Anthropic API call failed: {exc}") from exc

    def run_cli(self) -> None:
        """Launch an interactive CLI loop."""

        print("Close MCP CLI. Type 'exit' or 'quit' to end the session.")
        while True:
            try:
                user_input = input("You> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nSession terminated.")
                break

            if not user_input:
                continue

            if user_input.lower() in {"exit", "quit"}:
                print("Goodbye.")
                break

            try:
                assistant_reply = self.process_user_message(user_input)
                if assistant_reply:
                    print(f"Claude> {assistant_reply}")
            except Exception as exc:  # pragma: no cover - CLI level guard
                logger.exception("Failed to process user input.")
                print(f"[error] {exc}")


def parse_args(argv: Optional[Iterable[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Close MCP CLI chatbot.")
    parser.add_argument("--close-api-key", default=os.getenv("CLOSE_API_KEY"), help="Close API key (env CLOSE_API_KEY).")
    parser.add_argument(
        "--anthropic-api-key",
        default=os.getenv("ANTHROPIC_API_KEY"),
        help="Anthropic API key (env ANTHROPIC_API_KEY).",
    )
    parser.add_argument(
        "--close-base-url",
        default=os.getenv("CLOSE_BASE_URL"),
        help="Optional Close API base URL override.",
    )
    parser.add_argument(
        "--max-output-tokens",
        type=int,
        default=int(os.getenv("CLAUDE_MAX_OUTPUT_TOKENS", DEFAULT_MAX_OUTPUT_TOKENS)),
        help="Claude max output tokens.",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Claude model to use. Defaults to claude-sonnet-4.5.")
    parser.add_argument("--timeout", type=float, default=None, help="Close API request timeout in seconds.")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    return parser.parse_args(list(argv) if argv is not None else None)


def build_close_client(api_key: str, base_url: Optional[str], timeout: Optional[float]) -> CloseClient:
    kwargs: Dict[str, Any] = {}
    if base_url:
        kwargs["base_url"] = base_url
    if timeout is not None:
        kwargs["timeout"] = timeout
    return CloseClient(api_key, **kwargs)


def main(argv: Optional[Iterable[str]] = None) -> None:
    args = parse_args(argv)

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG, format='%(levelname)s: %(message)s')
    else:
        # Only show warnings and errors in non-verbose mode to keep CLI clean
        logging.basicConfig(level=logging.WARNING, format='%(levelname)s: %(message)s')

    if not args.close_api_key:
        raise SystemExit("A Close API key is required. Provide --close-api-key or set CLOSE_API_KEY.")

    if not args.anthropic_api_key:
        raise SystemExit("An Anthropic API key is required. Provide --anthropic-api-key or set ANTHROPIC_API_KEY.")

    close_client = build_close_client(args.close_api_key, args.close_base_url, args.timeout)
    claude_client = AnthropicClaudeClient(args.anthropic_api_key)

    server = CloseMCPServer(
        close_client=close_client,
        claude_client=claude_client,
        model=args.model,
        max_output_tokens=args.max_output_tokens,
    )
    server.run_cli()


if __name__ == "__main__":  # pragma: no cover
    main()
