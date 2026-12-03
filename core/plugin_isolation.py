"""Best-effort process isolation for JARVIS plugins.

This module isolates execution in a separate OS process. It is not a filesystem
or network sandbox: native OS sandboxing is platform-dependent and is only
available through platform-specific policy. The worker additionally applies
POSIX CPU/address-space limits and a caller-controlled timeout.
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import multiprocessing as mp
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace


_RESULT_LIMIT = 100_000
_REQUEST_LIMIT = 1_000_000


@dataclass(frozen=True)
class PluginProcessPolicy:
    timeout_seconds: float = 15.0
    max_cpu_seconds: int = 30
    max_address_space_mb: int = 512


def _literal_declaration(plugin_path: str) -> tuple[dict, dict | None]:
    """Read static metadata without importing or executing a plugin module."""
    import ast

    tree = ast.parse(Path(plugin_path).read_text(encoding="utf-8"), filename=plugin_path)
    if any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "on_app_start"
        for node in tree.body
    ):
        raise ValueError("isolated plugins cannot declare an in-process on_app_start hook")
    declarations = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        else:
            continue
        if not any(name in ("PLUGIN", "PLUGIN_SETTINGS") for name in names):
            continue
        try:
            value = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError) as exc:
            raise ValueError(
                f"isolated plugins must define static literal metadata ({names[0]})"
            ) from exc
        declarations.update({name: value for name in names if name in ("PLUGIN", "PLUGIN_SETTINGS")})
    metadata = declarations.get("PLUGIN")
    if not isinstance(metadata, dict):
        raise ValueError("isolated plugin must define a literal PLUGIN dictionary")
    settings = declarations.get("PLUGIN_SETTINGS")
    return metadata, settings if isinstance(settings, dict) else None


def _worker(
    plugin_path: str,
    module_name: str,
    parameters_json: str,
    connection,
    max_cpu_seconds: int,
    max_address_space_mb: int,
) -> None:
    try:
        if os.name == "posix":
            try:
                import resource

                cpu = max(1, int(max_cpu_seconds))
                resource.setrlimit(
                    resource.RLIMIT_CPU,
                    (cpu, cpu),
                )
                address_limit = max(64, int(max_address_space_mb)) * 1024 * 1024
                resource.setrlimit(
                    resource.RLIMIT_AS,
                    (address_limit, address_limit),
                )
            except (AttributeError, ValueError, OSError):
                pass

        import plugins

        plugin_parent = str(Path(plugin_path).resolve().parent)
        if plugin_parent not in plugins.__path__:
            plugins.__path__.append(plugin_parent)
        spec = importlib.util.spec_from_file_location(module_name, plugin_path)
        if spec is None or spec.loader is None:
            raise ImportError("could not build import spec")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        run_fn = getattr(module, "run", None)
        if not callable(run_fn):
            raise RuntimeError("plugin has no callable run()")

        sig = inspect.signature(run_fn)
        kwargs = {}
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
            has_var_kw = True
        else:
            has_var_kw = False
        if has_var_kw or "session_memory" in sig.parameters:
            kwargs["session_memory"] = None
        if has_var_kw or "player" in sig.parameters:
            kwargs["player"] = None
        result = str(run_fn(json.loads(parameters_json), **kwargs) or "Done.")
        if len(result) > _RESULT_LIMIT:
            result = result[:_RESULT_LIMIT] + "\n[plugin result truncated]"
        connection.send_bytes(
            json.dumps({"status": "ok", "message": result}).encode("utf-8")
        )
    except BaseException as exc:
        try:
            connection.send_bytes(
                json.dumps(
                    {"status": "error", "message": f"{type(exc).__name__}: {exc}"}
                ).encode("utf-8")
            )
        except BaseException:
            pass
    finally:
        try:
            connection.close()
        except BaseException:
            pass


def run_plugin_in_process(
    plugin_path: str,
    plugin_name: str,
    parameters: dict,
    policy: PluginProcessPolicy | None = None,
) -> str:
    """Run a plugin in a child process and enforce a bounded timeout."""
    policy = policy or PluginProcessPolicy()
    parameters_json = json.dumps(parameters or {}, ensure_ascii=False)
    if len(parameters_json.encode("utf-8")) > _REQUEST_LIMIT:
        raise ValueError(f"plugin request exceeds {_REQUEST_LIMIT} bytes")
    context = mp.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker,
        args=(
            str(plugin_path),
            f"plugins.{Path(plugin_path).stem}",
            parameters_json,
            send,
            policy.max_cpu_seconds,
            policy.max_address_space_mb,
        ),
        name=f"jarvis-plugin-{plugin_name}",
    )
    try:
        process.start()
        send.close()
        process.join(max(0.1, float(policy.timeout_seconds)))
        if process.is_alive():
            process.terminate()
            process.join(2.0)
            if process.is_alive():
                process.kill()
                process.join(1.0)
            return f"Plugin '{plugin_name}' exceeded the {policy.timeout_seconds:.1f}s execution timeout."
        if not receive.poll():
            return f"Plugin '{plugin_name}' worker crashed (exit code {process.exitcode})."
        try:
            payload = json.loads(receive.recv_bytes().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, EOFError) as exc:
            return f"Plugin '{plugin_name}' returned invalid worker data: {exc}"
        if payload.get("status") == "ok":
            return str(payload.get("message") or "Done.")
        return f"Plugin '{plugin_name}' crashed: {payload.get('message', 'unknown error')}"
    finally:
        try:
            send.close()
        except OSError:
            pass
        receive.close()
        if process.pid is not None and not process.is_alive():
            process.close()


def isolated_plugin_declaration(plugin_path: str):
    """Return a metadata-only module view without importing isolated plugin code."""
    metadata, settings = _literal_declaration(plugin_path)
    module = SimpleNamespace(
        PLUGIN=metadata,
        PLUGIN_SETTINGS=settings,
        run=lambda _parameters: "Isolated plugin placeholder",
    )
    return module
