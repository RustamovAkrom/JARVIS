"""Application-level commands for the background task engine.

This module contains no Qt dependencies. UI adapters can forward command
requests here and publish returned task snapshots through their own signals.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Protocol


class TaskEngineCommandsProtocol(Protocol):
    """Engine operations used by task command handlers."""

    def start(self, task: str, **options: Any) -> dict: ...

    def list(self, limit: int = 100) -> list[dict]: ...

    def get(self, task_id: str) -> dict | None: ...

    def delete_task(self, task_id: str) -> bool: ...

    def delete_history(self) -> int: ...

    def cancel(self, task_id: str, *, finish: bool = False) -> bool: ...

    def steer(self, task_id: str, note: str) -> bool: ...


class TaskCommandService:
    """Validate and execute assistant-facing task actions.

    ``on_change`` receives a fresh task snapshot after a successful mutation.
    UI integrations can use it to queue a view update on the GUI thread.
    """

    def __init__(
        self,
        engine: TaskEngineCommandsProtocol,
        *,
        on_change: Callable[[list[dict]], None] | None = None,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self._engine = engine
        self._on_change = on_change or (lambda _tasks: None)
        self._log = log or (lambda _message: None)

    def execute(self, action: str, payload: Mapping[str, Any] | None = None) -> dict:
        """Execute one assistant task command and return a JSON-safe result."""
        data = dict(payload or {})
        action = str(action or "").strip().lower()
        try:
            if action == "start":
                task_text = str(data.get("task") or data.get("query") or "").strip()
                if not task_text:
                    return {"ok": False, "error": "task description is required"}
                task = self._engine.start(
                    task_text,
                    agent=str(data.get("agent") or "general"),
                    minutes=data.get("minutes"),
                    rounds=data.get("rounds"),
                    deliver=str(data.get("deliver") or "voice"),
                    origin="assistant",
                    title=str(data.get("title") or ""),
                )
                self._changed()
                return {"ok": True, "task": task}

            if action in {"list", "search"}:
                tasks = self._engine.list(limit=100)
                if action == "search":
                    query = str(data.get("query") or "").strip().casefold()
                    if query:
                        tasks = [task for task in tasks if self._matches(task, query)]
                return {"ok": True, "tasks": tasks}

            if action == "delete":
                task_id = str(data.get("task_id") or "").strip()
                deleted = self._engine.delete_task(task_id)
                self._changed()
                return {"ok": deleted, "task_id": task_id}

            if action == "delete_history":
                deleted = self._engine.delete_history()
                self._changed()
                return {"ok": True, "deleted": deleted}

            task_id = str(data.get("task_id") or "").strip()
            if not task_id:
                return {"ok": False, "error": "task_id is required"}
            task = self._engine.get(task_id)
            if not task:
                return {"ok": False, "error": "task not found", "task_id": task_id}
            if action == "status":
                return {"ok": True, "task": task}
            if action == "cancel":
                return {"ok": self._engine.cancel(task_id), "task_id": task_id}
            if action == "finish":
                return {
                    "ok": self._engine.cancel(task_id, finish=True),
                    "task_id": task_id,
                }
            if action == "steer":
                note = str(data.get("note") or "").strip()
                if not note:
                    return {"ok": False, "error": "note is required"}
                return {
                    "ok": self._engine.steer(task_id, note),
                    "task_id": task_id,
                }
            if action == "retry":
                budget = task.get("budget") if isinstance(task.get("budget"), dict) else {}
                retry = self._engine.start(
                    task.get("task", ""),
                    agent=task.get("agent", "general"),
                    minutes=budget.get("minutes"),
                    rounds=budget.get("rounds"),
                    deliver=task.get("deliver", "panel"),
                    origin="assistant",
                    title=task.get("title", ""),
                )
                self._changed()
                return {"ok": True, "task": retry}
            if action == "result":
                return {
                    "ok": True,
                    "task": task,
                    "result": task.get("report") or task.get("result") or "",
                }
            return {"ok": False, "error": f"unknown action: {action}"}
        except Exception as exc:
            try:
                self._log(f"[Tasks] Tool action failed: {exc}")
            except Exception:
                pass
            return {"ok": False, "error": str(exc)}

    def _changed(self) -> None:
        try:
            self._on_change(self._engine.list(limit=100))
        except Exception:
            # Command success must not depend on a view-refresh callback.
            pass

    @staticmethod
    def _matches(task: Mapping[str, Any], query: str) -> bool:
        fields = ("title", "task", "report", "result", "id")
        return any(query in str(task.get(field) or "").casefold() for field in fields)
