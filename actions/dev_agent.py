import os
import shutil
import subprocess
import sys
import json
import re
import time
from pathlib import Path, PurePosixPath, PureWindowsPath

MAX_FIX_ATTEMPTS = 5
# Model choice, timeout and fallback ladder all live in core/gemini.py.
from core import gemini

MODEL_PLANNER = gemini.SMART
MODEL_WRITER = gemini.SMART


def _get_model(model_name: str = gemini.SMART):
    """Planning and writing whole files — the reasoning tier, and a long
    deadline because the answer is a source file rather than a sentence."""

    class _W:
        def generate_content(self, contents):
            resp = gemini.call(contents, tier=model_name, timeout_ms=60000)
            if resp is None:
                raise RuntimeError("every Gemini model on the ladder failed")
            return resp

    return _W()


def _strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```[a-zA-Z]*\r?\n?", "", text)
    text = re.sub(r"\r?\n?```\s*$", "", text)
    return text.strip()


def _is_rate_limit(error: Exception) -> bool:
    msg = str(error).lower()
    return "429" in msg or "quota" in msg or "resource_exhausted" in msg


def _parse_traceback(
    output: str, project_files: list[str]
) -> tuple[str | None, int | None]:

    pattern = re.compile(r'File ["\']([^"\']+\.py)["\'],\s+line\s+(\d+)', re.IGNORECASE)
    matches = pattern.findall(output)

    for raw_path, line_str in reversed(matches):
        raw_name = Path(raw_path).name
        for pf in project_files:
            if Path(pf).name == raw_name or pf == raw_path or raw_path.endswith(pf):
                return pf, int(line_str)

    return None, None


def _classify_error(output: str) -> str:

    low = output.lower()

    if any(x in low for x in ("no module named", "modulenotfounderror", "importerror")):
        return "dependency_error"

    if "syntaxerror" in low or "invalid syntax" in low:
        return "syntax_error"

    if "cannot import" in low or "importerror" in low:
        return "import_error"

    if any(
        x in low
        for x in (
            "traceback",
            "exception",
            "error:",
            "nameerror",
            "typeerror",
            "attributeerror",
            "valueerror",
            "keyerror",
            "indexerror",
            "zerodivisionerror",
            "filenotfounderror",
            "permissionerror",
        )
    ):
        return "runtime_error"

    return "none"


def _has_error(output: str, run_command: str) -> bool:

    low = output.lower()

    if "timed out" in low:
        return False

    if not output.strip():
        return False

    error_type = _classify_error(output)
    return error_type != "none"


class RateLimitError(Exception):
    pass


def _plan_project(description: str, language: str) -> dict:
    model = _get_model(MODEL_PLANNER)

    prompt = f"""You are a senior software architect. Create a minimal, complete file plan for this project.

Language: {language}
Description: {description}

Return ONLY valid JSON — no markdown, no explanation:
{{
  "project_name": "snake_case_name",
  "entry_point": "main.py",
  "files": [
    {{
      "path": "main.py",
      "description": "Entry point — what it does and which modules it imports",
      "imports": ["utils.helpers", "core.engine"]
    }},
    {{
      "path": "utils/helpers.py",
      "description": "Helper utilities — what functions it exposes",
      "imports": []
    }}
  ],
  "run_command": "python main.py",
  "dependencies": ["requests"]
}}

Critical rules:
1. List files in DEPENDENCY ORDER — files with no imports come first, entry point comes last.
2. The "imports" field must list every other project module this file imports (dot-notation, e.g. "utils.helpers").
3. Keep it minimal — only files truly needed.
4. Entry point must be in the files list.
5. Use relative paths only (e.g. "utils/helpers.py", not absolute paths).
6. Standard library modules (os, sys, json, etc.) do NOT go in "dependencies".

JSON:"""

    try:
        response = model.generate_content(prompt)
        raw = _strip_fences(response.text)
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Planner returned invalid JSON: {e}\nRaw: {response.text[:300]}"
        )
    except Exception as e:
        if _is_rate_limit(e):
            raise RateLimitError(str(e))
        raise


def _write_file(
    file_info: dict,
    project_description: str,
    all_files: list[dict],
    language: str,
    project_dir: Path,
    already_written: dict[str, str],
) -> str:
    model = _get_model(MODEL_WRITER)

    file_path = file_info["path"]
    file_desc = file_info.get("description", "")
    file_imports = file_info.get("imports", [])

    file_list = "\n".join(
        f"  [{i+1}] {f['path']}: {f.get('description', '')}"
        for i, f in enumerate(all_files)
    )

    dependency_context = ""
    for dep_dotted in file_imports:
        dep_path = dep_dotted.replace(".", "/") + ".py"
        if dep_path in already_written:
            code_snippet = already_written[dep_path][:2000]
            dependency_context += (
                f"\n\n--- {dep_path} (you must import from this) ---\n{code_snippet}"
            )

    lang_rules = ""
    if language.lower() == "python":
        lang_rules = """
Python-specific rules:
- Use type hints for all function signatures.
- Add docstrings for all public functions and classes.
- Use if __name__ == "__main__": guard in the entry point.
- For relative imports within the project, use: from utils.helpers import foo  (match the project structure exactly).
- Do NOT use implicit relative imports (from . import ...) unless it's a proper package with __init__.py.
- If this is a package subdirectory, create __init__.py files where needed."""
    elif language.lower() in ("javascript", "typescript", "js", "ts"):
        lang_rules = """
JS/TS-specific rules:
- Use ES modules (import/export), not CommonJS (require).
- Add JSDoc comments for all exported functions.
- Handle promise rejections with try/catch in async functions."""

    prompt = f"""You are a senior {language} developer writing production-quality code for a real project.

Project goal: {project_description}

Complete project file structure (in dependency order):
{file_list}

{f"Dependencies this file must import from other project files:{dependency_context}" if dependency_context else ""}

Your task: Write the complete, working code for: {file_path}
Purpose of this file: {file_desc}
{f"This file imports from: {', '.join(file_imports)}" if file_imports else "This file has no project-internal imports."}

{lang_rules}

General rules:
- Output ONLY raw code. Absolutely no explanation, no markdown, no triple backticks.
- Write COMPLETE, RUNNABLE code — no placeholders, no "# TODO", no "pass" stubs.
- Every import must either be from the standard library, listed dependencies, or the project files shown above.
- Match import paths EXACTLY to the file paths in the project structure (e.g. if file is "utils/helpers.py", import as "from utils.helpers import ...").
- Use proper error handling (try/except) where I/O or network calls are made.
- The code must work correctly when the project entry point is run from the project root directory.

Code for {file_path}:"""

    try:
        response = model.generate_content(prompt)
        code = _strip_fences(response.text)

        full_path = _resolve_project_file(project_dir, file_path)
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(code, encoding="utf-8")

        print(f"[DevAgent] ✅ Written: {file_path} ({len(code)} chars)")
        return code

    except Exception as e:
        if _is_rate_limit(e):
            raise RateLimitError(str(e))
        raise


def _resolve_project_file(project_dir: Path, relative_path: str) -> Path:
    """Resolve a generated project path without allowing writes outside it."""
    value = str(relative_path or "").strip()
    posix_path = PurePosixPath(value.replace("\\", "/"))
    windows_path = PureWindowsPath(value)
    if (
        not value
        or posix_path.is_absolute()
        or windows_path.is_absolute()
        or windows_path.drive
        or ".." in posix_path.parts
        or ".." in windows_path.parts
    ):
        raise ValueError(f"Project file path must be relative and contained: {value!r}")

    root = project_dir.resolve()
    target = root.joinpath(*posix_path.parts).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"Project file path escapes the project folder: {value!r}")
    return target


def _install_dependencies(dependencies: list[str], project_dir: Path) -> str:
    if not dependencies:
        return "No external dependencies."

    to_install = []
    for dep in dependencies:
        pkg_name = re.split(r"[>=<!]", dep)[0].strip()
        result = subprocess.run(
            [sys.executable, "-m", "pip", "show", pkg_name],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            to_install.append(dep)
        else:
            print(f"[DevAgent] ✓ Already installed: {pkg_name}")

    if not to_install:
        return f"All dependencies already installed: {', '.join(dependencies)}"

    print(f"[DevAgent] 📦 Installing: {to_install}")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install"] + to_install,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            cwd=str(project_dir),
        )
        if result.returncode == 0:
            return f"Installed: {', '.join(to_install)}"
        return f"Install warning (non-fatal): {result.stderr[:200]}"
    except subprocess.TimeoutExpired:
        return "Dependency install timed out (non-fatal)."
    except Exception as e:
        return f"Install error (non-fatal): {e}"


def _open_vscode(project_dir: Path) -> bool:
    if os.name == "nt":
        vscode_candidates = [
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Programs"
            / "Microsoft VS Code"
            / "Code.exe",
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
            / "Microsoft VS Code"
            / "Code.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
            / "Microsoft VS Code"
            / "Code.exe",
        ]
        commands = [
            [str(path), str(project_dir)]
            for path in vscode_candidates
            if path.is_file()
        ]
    elif sys.platform == "darwin":
        commands = [["open", "-a", "Visual Studio Code", "--args", str(project_dir)]]
    else:
        commands = [
            [command, str(project_dir)]
            for command in ("code", "code-insiders")
            if shutil.which(command)
        ]

    for command in commands:
        try:
            subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(1.5)
            print(f"[DevAgent] 💻 VSCode opened: {project_dir}")
            return True
        except Exception:
            continue
    return False


def _open_external_editor(project_dir: Path, editor: str) -> bool:
    """Open an editor only when the user explicitly requested an external app."""
    name = (editor or "vscode").strip().strip("\"'")
    if name.casefold() in {"vscode", "vs code", "visual studio code", "code"}:
        return _open_vscode(project_dir)
    executable = shutil.which(name)
    if not executable and Path(name).is_file():
        executable = str(Path(name).expanduser().resolve())
    if not executable:
        return False
    try:
        subprocess.Popen(
            [executable, str(project_dir)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (OSError, ValueError):
        return False


def _project_directory(project_path: str, project_name: str, planned_name: str) -> Path:
    """Choose a destination without reusing or overwriting an existing project."""
    explicit_path = bool(project_path.strip())
    if explicit_path:
        candidate = Path(project_path.strip().strip(chr(34) + chr(39))).expanduser()
        if not candidate.is_absolute():
            candidate = Path.home() / candidate
        candidate = candidate.resolve()
        if candidate.exists():
            if not candidate.is_dir():
                raise ValueError(f"Project path is a file, not a folder: {candidate}")
            try:
                next(candidate.iterdir())
            except StopIteration:
                return candidate
            raise FileExistsError(
                f"Project folder is not empty: {candidate}. Choose a new folder; "
                "existing project files will not be overwritten."
            )
        candidate.mkdir(parents=True, exist_ok=False)
        return candidate

    name = (
        re.sub(
            r"[^\w\-. ]", "_", project_name or planned_name or "jarvis_project"
        ).strip(" .")
        or "jarvis_project"
    )
    base = (Path.home() / "Desktop" / name).resolve()
    base.parent.mkdir(parents=True, exist_ok=True)

    # mkdir is the atomic reservation: if another process wins the same name,
    # move to the next suffix rather than reusing that directory.
    for suffix in range(1, 1000):
        candidate = base if suffix == 1 else base.with_name(f"{base.name}-{suffix}")
        try:
            candidate.mkdir(parents=False, exist_ok=False)
            return candidate
        except FileExistsError:
            if not candidate.is_dir():
                continue
    raise FileExistsError(f"Could not reserve a fresh project folder for: {base}")


def _run_project(run_command: str, project_dir: Path, timeout: int = 30) -> str:
    print(f"[DevAgent] 🚀 Running: {run_command}")
    try:
        parts = run_command.split()
        if parts[0].lower() == "python":
            parts[0] = sys.executable

        result = subprocess.run(
            parts,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(project_dir),
        )

        stdout = result.stdout.strip()
        stderr = result.stderr.strip()

        combined_parts = []
        if stdout:
            combined_parts.append(f"STDOUT:\n{stdout}")
        if stderr:
            combined_parts.append(f"STDERR:\n{stderr}")

        return "\n\n".join(combined_parts) if combined_parts else "Ran with no output."

    except subprocess.TimeoutExpired:
        return f"Timed out after {timeout}s — long-running app (server/GUI) is likely working."
    except FileNotFoundError as e:
        return f"Command not found: {e}"
    except Exception as e:
        return f"Run error: {e}"


def _try_auto_install(error_output: str, project_dir: Path) -> bool:
    """If there is a ModuleNotFoundError, tries to auto-install the missing package."""
    pattern = re.compile(
        r"No module named ['\"]([a-zA-Z0-9_\-\.]+)['\"]", re.IGNORECASE
    )
    match = pattern.search(error_output)
    if not match:
        return False

    pkg = match.group(1).replace("_", "-").split(".")[0]
    print(f"[DevAgent] 🔧 Auto-installing missing package: {pkg}")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", pkg],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            cwd=str(project_dir),
        )
        return result.returncode == 0
    except Exception:
        return False


def _fix_files(
    error_output: str,
    project_description: str,
    all_files: list[dict],
    file_codes: dict[str, str],
    language: str,
    project_dir: Path,
    entry_point: str,
) -> dict[str, str]:

    model = _get_model(MODEL_PLANNER)

    error_file, error_line = _parse_traceback(error_output, list(file_codes.keys()))
    error_type = _classify_error(error_output)

    files_to_fix: list[str] = []

    if error_file:
        files_to_fix.append(error_file)
        if error_type == "import_error":
            for fi in all_files:
                if error_file.replace("/", ".").replace(".py", "") in fi.get(
                    "imports", []
                ):
                    p = fi["path"]
                    if p not in files_to_fix:
                        files_to_fix.append(p)
    else:
        files_to_fix.append(entry_point)

    updated_codes: dict[str, str] = {}

    for fix_path in files_to_fix:
        current_code = file_codes.get(fix_path, "")

        other_ctx = ""
        for fp, code in file_codes.items():
            if fp != fix_path and code:
                snippet = code[:1500] + ("..." if len(code) > 1500 else "")
                other_ctx += f"\n--- {fp} ---\n{snippet}\n"

        line_hint = (
            f"\nError appears to be near line {error_line} in this file."
            if (error_line and fix_path == error_file)
            else ""
        )

        prompt = f"""You are an expert {language} debugger. Fix the broken file below.

Project goal: {project_description}

All project files:
{chr(10).join(f"  - {f['path']}: {f.get('description', '')}" for f in all_files)}

Other files for context (read-only — fix only the target file):
{other_ctx[:3500]}

File to fix: {fix_path}{line_hint}
Error type: {error_type}

Error output:
{error_output[:2500]}

Current (broken) code:
{current_code}

Rules:
- Output ONLY the complete fixed code. No explanation, no markdown, no backticks.
- Fix ALL errors visible in the error output.
- Keep all existing correct logic — do not remove working features.
- Ensure import paths match the actual project file structure exactly.
- Do NOT introduce new bugs or remove error handling.

Fixed code for {fix_path}:"""

        try:
            response = model.generate_content(prompt)
            fixed = _strip_fences(response.text)

            full_path = _resolve_project_file(project_dir, fix_path)
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(fixed, encoding="utf-8")

            updated_codes[fix_path] = fixed
            print(f"[DevAgent] 🔧 Fixed: {fix_path}")

        except Exception as e:
            if _is_rate_limit(e):
                raise RateLimitError(str(e))
            print(f"[DevAgent] ⚠️ Could not fix {fix_path}: {e}")

    return updated_codes


def _build_project(
    description: str,
    language: str,
    project_name: str,
    timeout: int,
    project_path: str = "",
    open_external: bool = False,
    external_editor: str = "vscode",
    speak=None,
    player=None,
) -> str:

    def log(msg: str):
        print(f"[DevAgent] {msg}")
        if player:
            player.write_log(f"[DevAgent] {msg}")

    log("Planning project structure...")
    try:
        plan = _plan_project(description, language)
    except RateLimitError:
        msg = "Rate limit reached, sir. Please try again in a moment."
        if speak:
            speak(msg)
        return msg
    except ValueError as e:
        msg = f"Planning failed: {e}"
        if speak:
            speak(msg)
        return msg

    proj_name = project_name or plan.get("project_name", "jarvis_project")
    try:
        project_dir = _project_directory(project_path, project_name, proj_name)
    except (OSError, ValueError) as exc:
        msg = f"Could not create the project folder: {exc}"
        if speak:
            speak(msg)
        return msg
    proj_name = project_dir.name

    files = plan.get("files", [])
    entry_point = plan.get("entry_point", "main.py")
    run_command = plan.get("run_command", f"python {entry_point}")
    dependencies = plan.get("dependencies", [])

    log(f"Project: {proj_name} | Files: {len(files)} | Entry: {entry_point}")

    def _dep_sort_key(fi: dict) -> int:
        return len(fi.get("imports", []))

    sorted_files = sorted(files, key=_dep_sort_key)

    file_codes: dict[str, str] = {}

    for file_info in sorted_files:
        file_path = file_info.get("path", "")
        if not file_path:
            continue

        log(f"Writing {file_path}...")
        for attempt in range(2):
            try:
                target_path = _resolve_project_file(project_dir, file_path)
                if target_path.exists():
                    raise FileExistsError(
                        f"Refusing to overwrite an existing project file: {file_path}"
                    )
                code = _write_file(
                    file_info=file_info,
                    project_description=description,
                    all_files=files,
                    language=language,
                    project_dir=project_dir,
                    already_written=file_codes,
                )
                file_codes[file_path] = code
                time.sleep(0.4)
                break
            except RateLimitError:
                if attempt == 0:
                    log("Rate limit — waiting 20s...")
                    time.sleep(20)
                else:
                    log(f"Rate limit retry failed for {file_path}, skipping.")
            except Exception as e:
                log(f"Failed to write {file_path}: {e}")
                break

    if not file_codes:
        msg = "I could not write any project files, sir."
        if speak:
            speak(msg)
        return msg

    if dependencies:
        install_result = _install_dependencies(dependencies, project_dir)
        log(install_result)

    external_opened = False

    def open_in_jarvis():
        if not open_external and player and hasattr(player, "open_project"):
            player.open_project(str(project_dir), entry_point)

    last_output = ""
    auto_installs = 0

    for attempt in range(1, MAX_FIX_ATTEMPTS + 1):
        log(f"Running project (attempt {attempt}/{MAX_FIX_ATTEMPTS})...")
        last_output = _run_project(run_command, project_dir, timeout)
        log(f"Output preview: {last_output[:150]}")

        if not _has_error(last_output, run_command):
            if open_external:
                external_opened = _open_external_editor(project_dir, external_editor)
                if not external_opened:
                    log(f"Could not start requested editor '{external_editor}'.")
            else:
                open_in_jarvis()
            msg = (
                f"Project '{proj_name}' is working, sir. "
                f"Built in {attempt} attempt{'s' if attempt > 1 else ''}. "
                f"Saved to: {project_dir}. "
                + (
                    "Opened in the requested editor."
                    if external_opened
                    else (
                        f"Could not start the requested editor '{external_editor}'."
                        if open_external
                        else "Opened in JARVIS Project Files."
                    )
                )
            )
            if speak:
                speak(msg)
            return f"{msg}\n\nOutput:\n{last_output}"

        if attempt == MAX_FIX_ATTEMPTS:
            break

        error_type = _classify_error(last_output)
        if error_type == "dependency_error" and auto_installs < 3:
            installed = _try_auto_install(last_output, project_dir)
            if installed:
                auto_installs += 1
                log("Missing dependency installed, retrying...")
                time.sleep(1)
                continue

        log(f"Fixing errors (type: {error_type})...")
        try:
            updated = _fix_files(
                error_output=last_output,
                project_description=description,
                all_files=files,
                file_codes=file_codes,
                language=language,
                project_dir=project_dir,
                entry_point=entry_point,
            )
            file_codes.update(updated)
            time.sleep(1)
        except RateLimitError:
            msg = f"Rate limit reached during fix. Project saved at {project_dir} and is available in JARVIS Project Files."
            if open_external:
                external_opened = _open_external_editor(project_dir, external_editor)
                if not external_opened:
                    msg += f" Could not start the requested editor '{external_editor}'."
            else:
                open_in_jarvis()
            if speak:
                speak(msg)
            return msg
        except Exception as e:
            log(f"Fix step failed: {e}")

    msg = (
        f"I couldn't fully fix '{proj_name}' after {MAX_FIX_ATTEMPTS} attempts, sir. "
        f"Project is saved at {project_dir} — open it in VSCode and check manually."
    )
    if open_external:
        external_opened = _open_external_editor(project_dir, external_editor)
        msg = (
            f"I couldn't fully fix '{proj_name}' after {MAX_FIX_ATTEMPTS} attempts, sir. "
            f"Project is saved at {project_dir}. "
            + (
                f"Opened in {external_editor}."
                if external_opened
                else f"Could not start {external_editor}."
            )
        )
    else:
        open_in_jarvis()
        msg = (
            f"I couldn't fully fix '{proj_name}' after {MAX_FIX_ATTEMPTS} attempts, sir. "
            f"Project is saved at {project_dir} and is open in JARVIS Project Files."
        )
    if speak:
        speak(msg)
    return f"{msg}\n\nLast error:\n{last_output[:600]}"


def dev_agent(
    parameters: dict,
    response=None,
    player=None,
    session_memory=None,
    speak=None,
) -> str:
    p = parameters or {}
    description = p.get("description", "").strip()
    language = p.get("language", "python").strip()
    project_name = p.get("project_name", "").strip()
    project_path = p.get("project_path", "").strip()
    open_external_value = p.get("open_external", False)
    open_external = open_external_value is True or str(
        open_external_value
    ).strip().casefold() in {"yes", "true", "1"}
    external_editor = str(p.get("external_editor", "vscode")).strip() or "vscode"
    timeout = int(p.get("timeout", 30))

    if not description:
        return "Please describe the project you want me to build, sir."

    return _build_project(
        description=description,
        language=language,
        project_name=project_name,
        timeout=timeout,
        project_path=project_path,
        open_external=open_external,
        external_editor=external_editor,
        speak=speak,
        player=player,
    )


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "dev_agent",
    "description": "Creates a project and opens it in JARVIS Project Files and its built-in editor by default. Use project_path when the user gives a folder path. Only open an external editor when explicitly requested; set open_external=true and external_editor to vscode or an editor executable. Then runs and fixes the project.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "description": {
                "type": "STRING",
                "description": "What the project should do",
            },
            "language": {
                "type": "STRING",
                "description": "Programming language (default: python)",
            },
            "project_name": {
                "type": "STRING",
                "description": "Optional project folder name",
            },
            "project_path": {
                "type": "STRING",
                "description": "Optional folder path, such as Desktop\\project_name. Defaults to a folder on the user's Desktop.",
            },
            "open_external": {
                "type": "BOOLEAN",
                "description": "True only when the user explicitly asks to open in an external editor.",
            },
            "external_editor": {
                "type": "STRING",
                "description": "External editor executable or vscode; used only when open_external is true.",
            },
            "timeout": {
                "type": "INTEGER",
                "description": "Run timeout in seconds (default: 30)",
            },
        },
        "required": ["description"],
    },
    "handler": dev_agent,
}
