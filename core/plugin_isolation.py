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
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

_RESULT_LIMIT = 100_000
_RESPONSE_LIMIT = _RESULT_LIMIT * 6 + 512
_REQUEST_LIMIT = 1_000_000
_workers_lock = threading.Lock()
_active_workers: set[mp.Process] = set()
_workers_stopping = False


@dataclass(frozen=True)
class PluginProcessPolicy:
    timeout_seconds: float = 15.0
    max_cpu_seconds: int = 30
    max_address_space_mb: int = 512


def _literal_declaration(plugin_path: str) -> tuple[dict, dict | None]:
    """Read static metadata without importing or executing a plugin module."""
    import ast

    tree = ast.parse(
        Path(plugin_path).read_text(encoding="utf-8"), filename=plugin_path
    )
    if any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "on_app_start"
        for node in tree.body
    ):
        raise ValueError(
            "isolated plugins cannot declare an in-process on_app_start hook"
        )
    declarations = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [
                target.id for target in node.targets if isinstance(target, ast.Name)
            ]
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
        declarations.update(
            {name: value for name in names if name in ("PLUGIN", "PLUGIN_SETTINGS")}
        )
    metadata = declarations.get("PLUGIN")
    if not isinstance(metadata, dict):
        raise ValueError("isolated plugin must define a literal PLUGIN dictionary")
    settings = declarations.get("PLUGIN_SETTINGS")
    return metadata, settings if isinstance(settings, dict) else None


def _validate_plugin_path(plugin_path: str, allowed_root: str | None) -> Path:
    path = Path(plugin_path)
    if path.is_symlink():
        raise ValueError("plugin path must not be a symlink")
    resolved = path.resolve(strict=True)
    if not resolved.is_file():
        raise ValueError("plugin path is not a regular file")
    if allowed_root is not None:
        root = Path(allowed_root).resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise ValueError("plugin path resolves outside its allowed directory")
    return resolved


def _load_plugin_module(plugin_path: str, module_name: str, allowed_root: str | None):
    resolved = _validate_plugin_path(plugin_path, allowed_root)
    with resolved.open("rb") as source_file:
        opened_stat = os.fstat(source_file.fileno())
        if allowed_root is not None:
            current_path = _validate_plugin_path(plugin_path, allowed_root)
            current_stat = os.stat(current_path)
            if (opened_stat.st_dev, opened_stat.st_ino) != (
                current_stat.st_dev,
                current_stat.st_ino,
            ):
                raise ValueError("plugin path changed while it was being opened")
        source = source_file.read()

    spec = importlib.util.spec_from_file_location(module_name, resolved)
    if spec is None or spec.loader is None:
        raise ImportError("could not build import spec")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        exec(compile(source, str(resolved), "exec"), module.__dict__)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


def _bounded_message(message: str) -> str:
    message = str(message)
    encoded = message.encode("utf-8", errors="replace")
    if len(encoded) <= _RESULT_LIMIT:
        return encoded.decode("utf-8")
    marker = b"\n[plugin result truncated]"
    content = encoded[: _RESULT_LIMIT - len(marker)]
    return content.decode("utf-8", errors="ignore") + marker.decode("ascii")


def _response_bytes(status: str, message: str) -> bytes:
    payload = json.dumps(
        {"status": status, "message": _bounded_message(message)},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(payload) > _RESPONSE_LIMIT:
        raise ValueError("plugin worker response exceeds the IPC size limit")
    return payload


def _error_result(plugin_name: str, reason: str) -> str:
    return json.dumps(
        {"status": "error", "plugin": plugin_name, "reason": str(reason)},
        ensure_ascii=False,
    )


def _decode_worker_response(data: bytes, plugin_name: str) -> str:
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return _error_result(plugin_name, f"invalid worker response: {exc}")
    if (
        not isinstance(payload, dict)
        or payload.get("status") not in {"ok", "error"}
        or not isinstance(payload.get("message"), str)
    ):
        return _error_result(plugin_name, "malformed worker response")
    if payload["status"] == "ok":
        return payload["message"] or "Done."
    return _error_result(plugin_name, payload["message"])


def _stop_worker(process: mp.Process) -> bool:
    if process.is_alive():
        try:
            process.terminate()
        except OSError:
            pass
        process.join(0.5)
    if process.is_alive():
        try:
            process.kill()
        except OSError:
            pass
        process.join(0.5)
    if not process.is_alive():
        process.join()
        process.close()
        return True
    return False


def shutdown_plugin_workers(timeout: float = 2.5) -> bool:
    """Terminate active plugin workers within one shared shutdown deadline.

    Reserve part of the timeout for forced termination. A worker that does not
    exit after terminate() must still receive a kill() request and a chance to
    be reaped before the caller's deadline expires.
    """
    global _workers_stopping
    timeout = float(timeout)
    if not 0 <= timeout < float("inf"):
        raise ValueError(
            "plugin worker shutdown timeout must be finite and non-negative"
        )
    deadline = time.monotonic() + min(timeout, 30.0)

    with _workers_lock:
        _workers_stopping = True
        try:
            workers = tuple(_active_workers)

            # Request graceful termination for every worker before waiting.
            for process in workers:
                if process.is_alive():
                    try:
                        process.terminate()
                    except (OSError, ValueError):
                        pass

            # Do not spend the entire shutdown budget waiting for terminate().
            # Keep a bounded grace period, leaving time for kill() and reaping.
            grace_deadline = min(
                deadline,
                time.monotonic() + min(0.5, timeout * 0.25),
            )
            for process in workers:
                if not process.is_alive():
                    continue
                remaining = max(0.0, grace_deadline - time.monotonic())
                if remaining:
                    process.join(remaining)

            # Force-stop every remaining worker before waiting for any one
            # worker, so a slow process cannot delay escalation for the rest.
            for process in workers:
                if not process.is_alive():
                    continue
                try:
                    process.kill()
                except (OSError, ValueError):
                    pass

            # Reap workers using the remaining shared deadline.
            # The thread that runs the plugin waits for the same process. When
            # it is the one that reaps it, join() here returns while is_alive()
            # is still true for a moment, so one look is not enough.
            for process in workers:
                while process.is_alive():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    process.join(min(remaining, 0.05))
                    time.sleep(0.001)

            return all(not process.is_alive() for process in workers)
        finally:
            _workers_stopping = False


def _worker(
    plugin_path: str,
    module_name: str,
    parameters_json: str,
    connection,
    allowed_root: str | None,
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

        resolved_path = _validate_plugin_path(plugin_path, allowed_root)
        plugin_parent = str(resolved_path.parent)
        if plugin_parent not in plugins.__path__:
            plugins.__path__.append(plugin_parent)
        module = _load_plugin_module(plugin_path, module_name, allowed_root)
        run_fn = getattr(module, "run", None)
        if not callable(run_fn):
            raise RuntimeError("plugin has no callable run()")

        sig = inspect.signature(run_fn)
        kwargs = {}
        if any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        ):
            has_var_kw = True
        else:
            has_var_kw = False
        if has_var_kw or "session_memory" in sig.parameters:
            kwargs["session_memory"] = None
        if has_var_kw or "player" in sig.parameters:
            kwargs["player"] = None
        result = str(run_fn(json.loads(parameters_json), **kwargs) or "Done.")
        connection.send_bytes(_response_bytes("ok", result))
    except BaseException as exc:
        try:
            connection.send_bytes(
                _response_bytes("error", f"{type(exc).__name__}: {exc}")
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
    *,
    allowed_root: str | None = None,
) -> str:
    """Run a plugin in a child process and enforce a bounded timeout."""
    policy = policy or PluginProcessPolicy()
    plugin_path = str(_validate_plugin_path(plugin_path, allowed_root))
    parameters_json = json.dumps(parameters or {}, ensure_ascii=False)
    if len(parameters_json.encode("utf-8")) > _REQUEST_LIMIT:
        raise ValueError(f"plugin request exceeds {_REQUEST_LIMIT} bytes")
    try:
        timeout = float(policy.timeout_seconds)
    except (TypeError, ValueError) as exc:
        raise ValueError("plugin timeout must be a finite positive number") from exc
    if not 0 < timeout < float("inf"):
        raise ValueError("plugin timeout must be a finite positive number")
    timeout = min(timeout, 300.0)
    context = mp.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker,
        args=(
            str(plugin_path),
            f"plugins.{Path(plugin_path).stem}",
            parameters_json,
            send,
            allowed_root,
            policy.max_cpu_seconds,
            policy.max_address_space_mb,
        ),
        name=f"jarvis-plugin-{plugin_name}",
    )
    deadline = time.monotonic() + timeout
    try:
        with _workers_lock:
            if _workers_stopping:
                return _error_result(plugin_name, "plugin workers are shutting down")
            process.start()
            _active_workers.add(process)
        send.close()
        response = None
        while response is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return _error_result(
                    plugin_name, f"execution timeout after {timeout:.1f}s"
                )
            if receive.poll(min(0.05, remaining)):
                try:
                    response = receive.recv_bytes(maxlength=_RESPONSE_LIMIT)
                except EOFError:
                    process.join(min(0.1, max(0.0, deadline - time.monotonic())))
                    if not process.is_alive():
                        return _error_result(
                            plugin_name,
                            "worker exited without a response "
                            f"(exit code {process.exitcode})",
                        )
                    return _error_result(plugin_name, "worker closed IPC unexpectedly")
                except OSError as exc:
                    return _error_result(plugin_name, f"invalid worker IPC: {exc}")
                break
            if not process.is_alive():
                if receive.poll(min(0.05, max(0.0, deadline - time.monotonic()))):
                    continue
                return _error_result(
                    plugin_name,
                    f"worker exited without a response (exit code {process.exitcode})",
                )

        remaining = max(0.0, deadline - time.monotonic())
        process.join(remaining)
        if process.is_alive():
            return _error_result(plugin_name, f"execution timeout after {timeout:.1f}s")
        return _decode_worker_response(response, plugin_name)
    finally:
        try:
            send.close()
        except OSError:
            pass
        receive.close()
        with _workers_lock:
            if process.pid is not None:
                if _stop_worker(process):
                    _active_workers.discard(process)


def isolated_plugin_declaration(plugin_path: str):
    """Return a metadata-only module view without importing isolated plugin code."""
    metadata, settings = _literal_declaration(plugin_path)
    module = SimpleNamespace(
        PLUGIN=metadata,
        PLUGIN_SETTINGS=settings,
        run=lambda _parameters: "Isolated plugin placeholder",
    )
    return module
