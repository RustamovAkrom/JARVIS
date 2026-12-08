from core.tasks.commands import TaskCommandService


class FakeTaskEngine:
    def __init__(self):
        self.tasks = {
            "task-1": {
                "id": "task-1",
                "title": "Write report",
                "task": "Write a report",
                "agent": "research",
                "budget": {"minutes": 10, "rounds": 3},
                "report": "Finished report",
            }
        }
        self.started = []

    def start(self, task, **options):
        result = {"task": task, **options}
        self.started.append(result)
        self.tasks["task-new"] = {"id": "task-new", **result}
        return result

    def list(self, limit=100):
        return list(self.tasks.values())[:limit]

    def get(self, task_id):
        return self.tasks.get(task_id)

    def delete_task(self, task_id):
        return self.tasks.pop(task_id, None) is not None

    def delete_history(self):
        count = len(self.tasks)
        self.tasks.clear()
        return count

    def cancel(self, task_id, *, finish=False):
        return task_id in self.tasks

    def steer(self, task_id, note):
        return task_id in self.tasks and bool(note)


def test_start_validates_and_forwards_assistant_defaults():
    engine = FakeTaskEngine()
    changed = []
    service = TaskCommandService(engine, on_change=changed.append)

    assert service.execute("start", {"task": "  Prepare notes  "}) == {
        "ok": True,
        "task": {
            "task": "Prepare notes",
            "agent": "general",
            "minutes": None,
            "rounds": None,
            "deliver": "voice",
            "origin": "assistant",
            "title": "",
        },
    }
    assert changed == [engine.list()]
    assert service.execute("start", {}) == {
        "ok": False,
        "error": "task description is required",
    }


def test_search_checks_task_content_and_reports():
    engine = FakeTaskEngine()
    service = TaskCommandService(engine)

    result = service.execute("search", {"query": "FINISHED"})

    assert result["ok"] is True
    assert [task["id"] for task in result["tasks"]] == ["task-1"]


def test_retry_preserves_task_budget_and_returns_report():
    engine = FakeTaskEngine()
    service = TaskCommandService(engine)

    retried = service.execute("retry", {"task_id": "task-1"})
    result = service.execute("result", {"task_id": "task-1"})

    assert retried["ok"] is True
    assert engine.started[-1] == {
        "task": "Write a report",
        "agent": "research",
        "minutes": 10,
        "rounds": 3,
        "deliver": "panel",
        "origin": "assistant",
        "title": "Write report",
    }
    assert result["result"] == "Finished report"


def test_missing_unknown_and_control_actions_are_safe():
    engine = FakeTaskEngine()
    service = TaskCommandService(engine)

    assert service.execute("status", {})["error"] == "task_id is required"
    assert service.execute("status", {"task_id": "missing"})["error"] == (
        "task not found"
    )
    assert service.execute("steer", {"task_id": "task-1"})["error"] == (
        "note is required"
    )
    assert service.execute("finish", {"task_id": "task-1"})["ok"] is True
    assert service.execute("unrecognized", {"task_id": "task-1"})["error"].startswith(
        "unknown action:"
    )


def test_mutation_callback_failure_does_not_turn_success_into_failure():
    engine = FakeTaskEngine()
    logs = []
    service = TaskCommandService(
        engine,
        on_change=lambda _tasks: (_ for _ in ()).throw(RuntimeError("refresh")),
        log=logs.append,
    )

    result = service.execute("delete", {"task_id": "task-1"})

    assert result == {"ok": True, "task_id": "task-1"}
    assert logs == []
