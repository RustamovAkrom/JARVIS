"""
dashboard/server.py — JARVIS Local HTTP Dashboard

Nothing listens until the user opens REMOTE CONTROL. It is then served over
HTTPS with a self-signed certificate made on this computer, plus a second layer
inside it: commands are encrypted with AES-256-GCM under a key derived from the
pairing code with PBKDF2. Without a certificate the server does not start; plain
HTTP needs an explicit ``"dashboard_https": false`` in the settings file.

Install deps:  pip install fastapi "uvicorn[standard]" cryptography
"""

import asyncio
import base64
import hashlib
import re
import secrets
import socket
import string
import urllib.parse
import threading
import time
from pathlib import Path
from core.runtime_paths import PATHS

_DEPS_OK = False
try:
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
    from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
    import uvicorn

    _DEPS_OK = True
except ImportError:
    pass

# python-multipart is required for file uploads — optional dependency
_UPLOAD_OK = False
try:
    from fastapi import UploadFile, File as FastAPIFile

    _UPLOAD_OK = True
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).parent / "static"
# The port people TYPE, and the port the app actually runs on.
#
# They are not the same, and that is the fix for the most confusing failure
# this dashboard had. A bare `192.168.1.108:8000` typed into a phone browser is
# tried over HTTP; against a TLS listener that means the connection is accepted,
# found to carry no handshake, and closed — which Chrome reports as "refused to
# connect". The server is running perfectly and the user is told it is off.
#
# So the port people reach for answers in the protocol they reach for it with,
# and sends them one hop to the secure one. The QR code carries the secure URL
# directly, so it never takes the hop.
PORT = 8000  # HTTP, redirects to SECURE_PORT
SECURE_PORT = 8001  # HTTPS, the dashboard itself
MAX_UPLOAD_MB = 500


def _make_uploads_dir() -> Path:
    """Return (and create) the cross-platform uploads folder."""
    for candidate in [
        Path.home() / "Downloads" / "JARVIS Uploads",
        Path.home() / "Documents" / "JARVIS Uploads",
        BASE_DIR / "uploads",
    ]:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except Exception:
            pass
    return BASE_DIR / "uploads"


UPLOADS_DIR = _make_uploads_dir()


def _get_gemini_key() -> str | None:
    try:
        import json as _json

        from core import config_secrets

        with open(PATHS.api_config_file, "r", encoding="utf-8") as f:
            return config_secrets.revealed(_json.load(f)).get("gemini_api_key")
    except Exception:
        return None


_KEY_CHARS = [
    c
    for c in (string.ascii_uppercase + string.digits)
    if c not in ("O", "I", "L", "0", "1")
]

# ── AES-256-CBC ───────────────────────────────────────────────────────────────
_AES_SALT = b"JARVIS-DASHBOARD-v1"


# Rounds for the pairing key -> AES key derivation.
#
# WHY THIS IS NOT ONE ROUND OF SHA-256, WHICH IS WHAT IT WAS
#     The pairing key is short because a person has to read it off a screen and
#     type it into a phone. Eight characters from a 31-letter alphabet is about
#     forty bits — fine against someone guessing at the login endpoint, which
#     is rate limited below, and NOT fine against someone who captured one
#     encrypted command and can guess offline as fast as their GPU allows.
#
#     At one round of SHA-256 that offline search is seconds. PBKDF2 at 200k
#     rounds makes each guess about five orders of magnitude more expensive
#     while costing this server ~80 ms once per session, at pairing time, where
#     nobody is waiting on a millisecond.
_KDF_ROUNDS = 200_000


def _derive_key(session_key: str) -> bytes:
    """Pairing key → 32-byte AES-256 key, deliberately slowly. See _KDF_ROUNDS."""
    return hashlib.pbkdf2_hmac(
        "sha256", session_key.encode("utf-8"), _AES_SALT, _KDF_ROUNDS, dklen=32
    )


def _decrypt(aes_key: bytes, enc_b64: str) -> str:
    """Decrypt base64(nonce[12] ‖ ciphertext‖tag) with AES-256-GCM.

    GCM RATHER THAN THE CBC THIS REPLACES
        CBC has no authentication. It hides a message and does nothing to stop
        one being CHANGED: an attacker on the same network can flip bits in the
        ciphertext and the server decrypts whatever falls out, with no way to
        tell. For a channel whose whole purpose is carrying commands to an
        assistant that opens applications and sends messages, "the text was
        secret" is the smaller half of what matters — "the text is the one that
        was sent" is the other half, and CBC never provided it.

        GCM authenticates as it decrypts. A single altered byte raises
        InvalidTag and the request is refused rather than obeyed.

    The old CBC path is not kept as a fallback on purpose. An attacker who can
    choose which format the server accepts can simply choose the weak one, and
    a downgrade left available is a downgrade that will be used.
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    raw = base64.b64decode(enc_b64)
    if len(raw) < 13:
        raise ValueError("ciphertext too short to contain a nonce")
    nonce, payload = raw[:12], raw[12:]
    return AESGCM(aes_key).decrypt(nonce, payload, None).decode("utf-8")


_BLOCK_CACHE = None


def blocking_firewall_rules() -> list:
    """Inbound Windows BLOCK rules aimed at the interpreter running this app.

    Public, read-only and never elevated, so the interface can warn about the
    one failure that is invisible from inside the app: a block rule overrides
    every allow rule, so the server listens correctly and the phone still
    cannot reach it. Empty on every other platform and whenever nothing is
    blocked.

    -> [(rule name, program path), ...]
    """
    import sys

    if sys.platform != "win32":
        return []

    # Cached for the process. Reading every inbound rule costs about a second,
    # and this is called from the Qt thread when the Remote Control panel
    # opens — a second of frozen interface every time, for an answer that only
    # changes when somebody edits their firewall.
    global _BLOCK_CACHE
    if _BLOCK_CACHE is not None:
        return _BLOCK_CACHE
    import os
    import subprocess

    py_exe = sys.executable
    sibling = os.path.join(
        os.path.dirname(py_exe),
        "pythonw.exe" if py_exe.lower().endswith("python.exe") else "python.exe",
    )
    wanted = {py_exe.lower()}
    if os.path.exists(sibling):
        wanted.add(sibling.lower())

    found: list = []
    try:
        r = subprocess.run(
            [
                "netsh",
                "advfirewall",
                "firewall",
                "show",
                "rule",
                "name=all",
                "dir=in",
                "verbose",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        name = program = None
        for line in r.stdout.splitlines():
            if line.startswith("Rule Name:"):
                name = line.split(":", 1)[1].strip()
                program = None
            elif line.startswith("Program:"):
                program = line.split(":", 1)[1].strip().lower()
            elif line.startswith("Action:"):
                if (
                    name
                    and program
                    and program in wanted
                    and line.split(":", 1)[1].strip().lower() == "block"
                    and (name, program) not in found
                ):
                    found.append((name, program))
    except Exception as exc:
        print(f"[Dashboard] could not read the firewall rules: {exc}")
    _BLOCK_CACHE = found
    return found


_ACCESS_ASKED = False


def report_network_access(*ports: int) -> bool:
    """Read-only, never elevated: can a phone reach the dashboard? Prints why
    not. Called at startup instead of fixing anything.

    WHY STARTUP NO LONGER FIXES IT
        It used to repair the firewall on every launch, and repairing it needs
        administrator rights — so the app greeted people with Windows' "allow
        this app to make changes to your device?" dialog before it had done
        anything. On a machine where a Windows firewall popup had once been
        cancelled, that block rule came back and so did the dialog, every
        single start. For an open-source app that is the worst first
        impression available: an unexplained request for admin. The repair now
        happens only when somebody opens REMOTE CONTROL — the one feature that
        needs it — where the dialog has an obvious reason.
    """
    import sys

    if sys.platform != "win32":
        return True
    try:
        blocked = blocking_firewall_rules()
    except Exception:
        return True
    if blocked:
        print(
            "[Dashboard] Windows Firewall is blocking this Python from the "
            "network — the phone dashboard will not connect until that is "
            "fixed. Remove the block rule for Python in Windows Defender "
            "Firewall > Inbound Rules."
        )
        return False
    return True


def fix_network_access(*ports: int) -> None:
    """Make the dashboard reachable from the phone — at most once per run,
    and only because the user asked for the phone dashboard."""
    global _ACCESS_ASKED
    if _ACCESS_ASKED:
        return
    _ACCESS_ASKED = True
    _ensure_network_access(*ports)


def _firewall_script(
    port_rules: dict, blocked: list, program_rule: str, programs: list, ports: tuple
) -> str:
    """PowerShell that opens the dashboard's ports, and nothing else.

    Rule names and paths come from the system, so each is quoted as a literal.
    Allow rules cover private networks only.
    """

    def quote(value) -> str:
        return "'" + str(value).replace("'", "''") + "'"

    netsh = "& $env:SystemRoot\\System32\\netsh.exe advfirewall firewall"
    lines = ["$failed = 0"]

    def run(arguments: str) -> None:
        lines.append(f"{netsh} {arguments}; if ($LASTEXITCODE) {{ $failed = 1 }}")

    # Blocks first: Windows lets a block rule win over any allow rule.
    for name in dict.fromkeys(blocked):
        run(f"delete rule {quote('name=' + name)} dir=in")
    for port, name in port_rules.items():
        run(
            f"add rule {quote('name=' + name)} protocol=TCP dir=in "
            f"localport={int(port)} action=allow profile=private,domain"
        )
    if program_rule:
        # Replaced, not appended; absent the first time, so not a failure.
        lines.append(f"{netsh} delete rule {quote('name=' + program_rule)} dir=in")
        allowed = ",".join(str(int(port)) for port in ports)
        for program in programs:
            run(
                f"add rule {quote('name=' + program_rule)} dir=in action=allow "
                f"{quote('program=' + program)} protocol=TCP "
                f"{quote('localport=' + allowed)} profile=private,domain enable=yes"
            )
    lines.append("exit $failed")
    return "\n".join(lines)


def _ensure_network_access(*ports: int) -> None:
    """Cross-platform, best-effort: open port in the OS firewall for LAN access.

    Runs in a background thread. Only ever reached through fix_network_access,
    i.e. from the user opening REMOTE CONTROL — never at startup.

    Windows : runs netsh elevated via ShellExecuteW (native UAC dialog).
    macOS   : osascript admin dialog if the Application Firewall is on.
    Linux   : pkexec GUI → sudo -n → prints manual command as fallback.
    """
    import sys, subprocess, os

    # ── Windows ──────────────────────────────────────────────────────────────
    if sys.platform == "win32":
        import ctypes, time

        global _BLOCK_CACHE

        # Every port in one pass. Called once per port, this asked for
        # elevation once per port — two UAC dialogs for one dashboard, and two
        # racing .bat files whose output interleaved into contradictory
        # messages on the console.
        port_rules = {pt: f"JARVIS Dashboard Port {pt}" for pt in ports}
        prog_rule = "JARVIS Dashboard Python"

        # BOTH interpreters, because the app runs under either one.
        #
        # THIS IS THE BUG THAT MADE THE PHONE UNREACHABLE FROM THE SHORTCUT.
        #     Started from an editor the app runs under `python.exe`. The
        #     desktop shortcut targets `pythonw.exe`, so that there is no
        #     console window — a different executable, and Windows Firewall
        #     rules are per-executable. Allowing one said nothing about the
        #     other, and the symptom was a dashboard that worked when launched
        #     one way and "refused to connect" when launched the other, on the
        #     same machine and the same network.
        py_exe = sys.executable
        _sibling = os.path.join(
            os.path.dirname(py_exe),
            "pythonw.exe" if py_exe.lower().endswith("python.exe") else "python.exe",
        )
        py_exes = [py_exe] + ([_sibling] if os.path.exists(_sibling) else [])

        def _netsh_rule_exists(name: str) -> bool:
            try:
                r = subprocess.run(
                    [
                        "netsh",
                        "advfirewall",
                        "firewall",
                        "show",
                        "rule",
                        f"name={name}",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=5,
                )
                return r.returncode == 0 and "No rules match" not in r.stdout
            except Exception:
                return False

        def _network_is_public() -> bool:
            try:
                r = subprocess.run(
                    [
                        "powershell",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        "(Get-NetConnectionProfile | "
                        "Where-Object {$_.NetworkCategory -eq 'Public'} | "
                        "Measure-Object).Count",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=6,
                )
                return r.stdout.strip() not in ("", "0")
            except Exception:
                return False

        # One implementation, at module scope — see blocking_firewall_rules().
        # There were briefly two, and they disagreed about their return type,
        # which surfaced as 'too many values to unpack' in the error path.
        blocked = blocking_firewall_rules()
        missing_ports = [
            pt for pt, nm in port_rules.items() if not _netsh_rule_exists(nm)
        ]
        need_prog = not _netsh_rule_exists(prog_rule)
        if _network_is_public():
            print(
                "[Dashboard] This network is set to Public in Windows, which "
                "blocks phones on it. If it is your own network, set it to "
                "Private in Settings > Network & internet. JARVIS will not "
                "change that for you — on public Wi-Fi it would expose this "
                "computer."
            )
        need_private = False

        if blocked:
            print(
                f"[Dashboard] Windows is BLOCKING inbound connections to "
                f"{', '.join(sorted(set(os.path.basename(e) for e in py_exes)))} "
                f"({len(blocked)} block rule(s)). Your phone cannot reach the "
                f"dashboard until those are removed — asking for permission "
                f"to do that now."
            )

        if not missing_ports and not need_prog and not need_private and not blocked:
            return  # already fully configured

        script = _firewall_script(
            {pt: port_rules[pt] for pt in missing_ports},
            [name for name, _program in blocked],
            prog_rule if (need_prog or blocked) else "",
            py_exes,
            ports,
        )

        # Say what will be attempted, so a UAC prompt nobody expected has a
        # reason attached to it in the terminal.
        if blocked:
            print(
                "[Dashboard] The Windows prompt about to appear is JARVIS "
                "removing those block rules. Declining it leaves the phone "
                "dashboard unreachable, and nothing else is affected."
            )

        # The commands travel in the argument list, never through a file: a script
        # in %TEMP% could be replaced by any program of this user between being
        # written and being run with administrator rights.
        powershell = os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"),
            r"System32\WindowsPowerShell\v1.0\powershell.exe",
        )
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        arguments = ["-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]

        # ── Try running directly (succeeds when already admin) ────────────────
        try:
            r = subprocess.run(
                [powershell, *arguments], capture_output=True, timeout=20
            )
            if r.returncode == 0:
                print(
                    f"[Dashboard] Firewall configured for {', '.join(str(pt) for pt in ports)}."
                )
                return
        except Exception:
            pass

        # ── ShellExecuteW: native UAC elevation (most reliable on Windows) ────
        # ShellExecuteW with verb "runas" always shows the UAC dialog regardless
        # of UAC level settings. Non-blocking — uvicorn is already running.
        print("[Dashboard] One-time network setup required.")
        print("[Dashboard] >>> A Windows security dialog will appear — click 'Yes' <<<")
        try:
            ret = ctypes.windll.shell32.ShellExecuteW(
                None,  # hwnd  (no parent window)
                "runas",  # verb  (request elevation)
                powershell,  # file
                " ".join(arguments),  # params
                None,  # working dir
                0,  # SW_HIDE (run without a visible cmd window)
            )
            if int(ret) > 32:
                # ShellExecuteW returns immediately; the rules take a moment.
                time.sleep(4)
                _BLOCK_CACHE = None  # read the rules again, not the old answer
                # CHECK, DO NOT ASSUME. ShellExecuteW succeeding means the
                # dialog was accepted, not that netsh did what was asked — and
                # the whole point of this release is not to report an outcome
                # nobody looked at.
                still = blocking_firewall_rules()
                if still:
                    print(
                        "[Dashboard] ⚠️  Windows is STILL blocking inbound "
                        "connections to this interpreter."
                    )
                    print(
                        "[Dashboard] ⚠️  Remove these by hand in Windows "
                        "Defender Firewall > Inbound Rules: "
                        + ", ".join(sorted({n for n, _ in still}))
                    )
                else:
                    print(
                        f"[Dashboard] Network setup complete — "
                        f"{', '.join(str(pt) for pt in ports)} open."
                    )
                    print("[Dashboard] Refresh your phone browser to connect.")
            else:
                print("[Dashboard] Setup was not allowed.")
                if blocked:
                    print(
                        "[Dashboard] Your phone CANNOT reach the dashboard "
                        "until this is done: Windows has block rules for "
                        + ", ".join(sorted({n for n, _ in blocked}))
                        + " which override every allow rule."
                    )
                    print(
                        "[Dashboard] Either restart JARVIS and accept the "
                        "prompt, or delete those rules in Windows Defender "
                        "Firewall > Inbound Rules."
                    )
                else:
                    print(
                        "[Dashboard] Phone connections may fail until JARVIS "
                        "is run as Administrator."
                    )
        except Exception as e:
            print(f"[Dashboard] Firewall setup error: {e}")
        return

    # ── macOS ─────────────────────────────────────────────────────────────────
    if sys.platform == "darwin":
        fw_ctl = "/usr/libexec/ApplicationFirewall/socketfilterfw"
        try:
            r = subprocess.run(
                [fw_ctl, "--getglobalstate"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
            if "disabled" in r.stdout.lower():
                return  # firewall off — nothing to do

            py = sys.executable
            listed = subprocess.run(
                [fw_ctl, "--listapps"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
            if py in listed.stdout:
                return  # already allowed

            print(
                "[Dashboard] One-time network setup — enter your password in the macOS dialog."
            )
            subprocess.run(
                [
                    "osascript",
                    "-e",
                    f'do shell script "{fw_ctl} --add {py} && {fw_ctl} --unblockapp {py}"'
                    f" with administrator privileges",
                ],
                timeout=60,
            )
        except Exception:
            pass  # macOS firewall is off by default — silent failure is fine
        return

    # ── Linux ─────────────────────────────────────────────────────────────────
    for port in ports:
        _open_linux_port(port)


def _open_linux_port(port: int) -> None:
    """Allow one TCP port through whichever Linux firewall is active."""
    import subprocess

    def _privileged(cmd: list[str]) -> bool:
        for prefix in (["pkexec"], ["sudo", "-n"]):
            try:
                r = subprocess.run(prefix + cmd, capture_output=True, timeout=30)
                if r.returncode == 0:
                    return True
            except Exception:
                pass
        return False

    try:  # ufw
        r = subprocess.run(
            ["ufw", "status"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        if "active" in r.stdout.lower():
            if _privileged(["ufw", "allow", f"{port}/tcp"]):
                print(f"[Dashboard] ufw: port {port} allowed.")
            else:
                print(f"[Dashboard] Run manually:  sudo ufw allow {port}/tcp")
            return
    except FileNotFoundError:
        pass

    try:  # firewalld
        r = subprocess.run(
            ["firewall-cmd", "--state"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        if "running" in r.stdout.lower():
            ok = _privileged(
                ["firewall-cmd", "--add-port", f"{port}/tcp", "--permanent"]
            ) and _privileged(["firewall-cmd", "--reload"])
            if ok:
                print(f"[Dashboard] firewalld: port {port} allowed.")
            else:
                print(
                    f"[Dashboard] Run manually:  sudo firewall-cmd --add-port={port}/tcp --permanent && sudo firewall-cmd --reload"
                )
            return
    except FileNotFoundError:
        pass

    try:  # iptables (not persistent but works until reboot)
        r = subprocess.run(
            ["iptables", "-L", "INPUT", "-n"], capture_output=True, timeout=5
        )
        if r.returncode == 0:
            if _privileged(
                [
                    "iptables",
                    "-A",
                    "INPUT",
                    "-p",
                    "tcp",
                    "--dport",
                    str(port),
                    "-j",
                    "ACCEPT",
                ]
            ):
                print(f"[Dashboard] iptables: port {port} opened.")
            else:
                print(
                    f"[Dashboard] Run manually:  sudo iptables -A INPUT -p tcp --dport {port} -j ACCEPT"
                )
    except FileNotFoundError:
        pass  # no iptables means firewall is probably off — nothing to do


# ── helpers ───────────────────────────────────────────────────────────────────


def _local_ip() -> str:
    """Return the best LAN-facing IPv4 address, no internet required."""
    # Method 1: route trick (fast, works when internet is available)
    for probe in ("8.8.8.8", "1.1.1.1", "192.168.1.1"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            s.connect((probe, 80))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith("127."):
                return ip
        except Exception:
            pass

    # Method 2: hostname resolution (works offline on most systems)
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if not ip.startswith("127."):
            return ip
    except Exception:
        pass

    # Method 3: enumerate all interfaces (fully offline, no external deps)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                return ip
    except Exception:
        pass

    return "127.0.0.1"


def _bind_host(ip: str) -> str:
    """Bind loopback fallback to all interfaces, retaining TLS and token auth."""
    # macOS may select a LAN address for the dashboard. If discovery falls back
    # to loopback, wildcard binding keeps local clients reachable consistently.
    return "0.0.0.0" if ip == "127.0.0.1" else ip


def _cert_is_current(path: Path) -> bool:
    """Is the certificate in date and made for this computer's address?

    An address the certificate does not name gives the phone a second, more
    alarming warning, so a new network means a new certificate.
    """
    try:
        import datetime
        import ipaddress
        from cryptography import x509

        cert = x509.load_pem_x509_certificate(path.read_bytes())
        now = datetime.datetime.now(datetime.timezone.utc)
        if not cert.not_valid_before_utc <= now < cert.not_valid_after_utc:
            return False
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        return ipaddress.ip_address(_local_ip()) in names.value.get_values_for_type(
            x509.IPAddress
        )
    except Exception:
        return False


def certificate_fingerprint() -> str:
    """SHA-256 of the certificate, as phones display it; "" when there is none."""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes

        pem = (PATHS.config_dir / "certs" / "jarvis.crt").read_bytes()
        digest = x509.load_pem_x509_certificate(pem).fingerprint(hashes.SHA256())
        return ":".join(f"{byte:02X}" for byte in digest)
    except Exception:
        return ""


def _ensure_certs() -> bool:
    """
    Make sure config/certs holds a TLS key pair, generating a self-signed one the
    first time the dashboard runs.

    The pair is deliberately NOT shipped in the repository. A private key that
    every user downloads is the same as having no private key at all: anyone can
    present a certificate that matches it. Generating locally gives each install
    its own key, costs about a second, and happens exactly once.

    Returns True when a usable pair exists afterwards. On False the dashboard
    does not start: it never falls back to plain HTTP by itself.
    """
    certs = PATHS.config_dir / "certs"
    key_p = certs / "jarvis.key"
    crt_p = certs / "jarvis.crt"
    if key_p.exists() and crt_p.exists() and _cert_is_current(crt_p):
        return True

    try:
        import datetime
        import ipaddress
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    except ImportError:
        print("[Dashboard] cryptography not installed — no certificate.")
        print("[Dashboard] For HTTPS run:  pip install cryptography")
        return False

    try:
        certs.mkdir(parents=True, exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

        who = x509.Name(
            [
                x509.NameAttribute(NameOID.COMMON_NAME, "JARVIS Dashboard"),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, "JARVIS"),
            ]
        )

        # The SAN has to cover every address the phone might use: the LAN IP the
        # QR code encodes, plus localhost when testing on the machine itself.
        alt = [
            x509.DNSName("localhost"),
            x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
        ]
        try:
            lan = _local_ip()
            if not lan.startswith("127."):
                alt.append(x509.IPAddress(ipaddress.IPv4Address(lan)))
        except Exception:
            pass  # no LAN address resolvable — localhost entries still work

        # Timezone-aware UTC: datetime.utcnow() is deprecated from Python 3.12 on,
        # and the builder normalises aware values to UTC itself.
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(who)
            .issuer_name(who)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            # iOS refuses server certificates valid for longer than 825 days.
            .not_valid_after(now + datetime.timedelta(days=820))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(
                x509.BasicConstraints(ca=False, path_length=None), critical=True
            )
            .add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
                critical=False,
            )
            .sign(key, hashes.SHA256())
        )

        key_p.write_bytes(
            key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        crt_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

        try:
            import os as _os

            _os.chmod(key_p, 0o600)  # best effort — largely a no-op on Windows
        except Exception:
            pass

        print(
            f"[Dashboard] Generated a self-signed certificate for this machine: {certs}"
        )
        return True
    except Exception as e:
        print(f"[Dashboard] Certificate generation failed ({type(e).__name__}).")
        return False


def _read(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding="utf-8")


# ── DashboardServer ───────────────────────────────────────────────────────────

# How long an auth token stays valid, and how many failed logins an address
# gets before it has to wait.
#
# The old code had neither. A token, once issued, worked until the process
# ended — no expiry, no logout — and /login accepted unlimited guesses at the
# pairing key as fast as a script could send them. Eight characters is a large
# space, but "large" is not the same as "let them try forever": the point of a
# limit is that an attacker's cost grows while a person who mistypes their key
# twice never notices it exists.
_TOKEN_TTL_SECONDS = 12 * 3600
_LOGIN_MAX_TRIES = 6
_LOGIN_WINDOW = 300.0  # seconds the counter looks back over
_LOGIN_LOCKOUT = 300.0  # seconds an address waits after using them up


class _Throttle:
    """Failed-attempt counter, per client address.

    Deliberately tiny and in memory: it protects a pairing key that is itself
    only alive for ten minutes, so nothing here needs to survive a restart.
    Successful logins clear the count, which keeps a household on one address
    from locking itself out because somebody fumbled the code once.
    """

    def __init__(self):
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def blocked_for(self, who: str) -> float:
        """Seconds this address must wait, or 0."""
        now = time.time()
        with self._lock:
            tries = [t for t in self._fails.get(who, []) if now - t < _LOGIN_WINDOW]
            self._fails[who] = tries
            if len(tries) < _LOGIN_MAX_TRIES:
                return 0.0
            return max(0.0, _LOGIN_LOCKOUT - (now - tries[-1]))

    def record_failure(self, who: str) -> None:
        with self._lock:
            self._fails.setdefault(who, []).append(time.time())

    def clear(self, who: str) -> None:
        with self._lock:
            self._fails.pop(who, None)


class DashboardServer:
    def __init__(self):
        self._ip = _local_ip()
        # token -> issued-at. A set had no way to expire anything; this does,
        # and `_auth` sweeps as it reads so nothing has to run a timer.
        self._tokens: dict[str, float] = {}
        self._token_keys: dict[str, str] = {}  # auth_token → session_key
        self._aes_cache: dict[str, bytes] = {}  # session_key → AES bytes
        # socket -> the token it was opened with, re-checked while it is open
        self._clients: dict[WebSocket, str] = {}
        self._history: list[dict] = []
        self._command_queue = asyncio.Queue()
        self._wake_callback = None
        self._connect_callback = None
        self._pending_keys: dict[str, float] = {}
        self._throttle = _Throttle()
        self._device_sessions: dict[str, dict] = {}  # device_token → {session_key}
        self._phone_audio_queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._uploads_dir = UPLOADS_DIR
        # Set by serve() when the port could not be taken, so the UI can say
        # why the QR code leads nowhere instead of showing it regardless.
        self._bind_error: str = ""
        self._stopping: bool = False
        self._server = None
        self._redirect_server = None
        self._redirect_task: asyncio.Task | None = None
        self._redirecting: bool = False
        self._background: set[asyncio.Task] = set()
        # Set when the listener is up or has failed (see _bind_error).
        self._settled = threading.Event()
        self._start_lock = threading.Lock()
        self._start_future = None
        self._login_html = _read("login.html")
        self._app_html = _read("app.html")
        self.app = self._build_app()

    # ── one-time key management ───────────────────────────────────────────

    def new_key(self, expiry_secs: int = 600) -> str:
        now = time.time()
        self._pending_keys = {k: v for k, v in self._pending_keys.items() if v > now}
        key = "".join(secrets.choice(_KEY_CHARS) for _ in range(8))
        self._pending_keys[key] = now + expiry_secs
        return key

    @staticmethod
    def _plain_http_chosen() -> bool:
        """Did the user explicitly choose plain HTTP?

        HTTPS is the default because this channel carries commands to a program
        that can act on the computer, along with the tokens that authorise them.
        The cost is a warning page on each phone, since nobody can issue a
        trusted certificate for a home address, and some QR scanners open links
        in a view that cannot get past it: those need the normal browser.

        ``"dashboard_https": false`` remains for a phone that cannot be made to
        accept the certificate. A missing or unreadable setting means HTTPS.
        """
        try:
            import json as _json

            with open(PATHS.api_config_file, "r", encoding="utf-8") as f:
                return _json.load(f).get("dashboard_https") is False
        except Exception:
            return False

    @classmethod
    def _ssl_enabled(cls) -> bool:
        """HTTPS is wanted and its certificate is in place."""
        if cls._plain_http_chosen():
            return False
        certs = PATHS.config_dir / "certs"
        return (certs / "jarvis.key").exists() and (certs / "jarvis.crt").exists()

    def get_url(self) -> str:
        """The full URL the QR code carries — always with its scheme, so a
        scanner never has to guess."""
        if self._plain_http_chosen():
            return f"http://{self._ip}:{PORT}"
        return f"https://{self._ip}:{SECURE_PORT}"

    def get_manual_url(self) -> str:
        """What to type into a phone browser by hand.

        Points at the redirect port when TLS is on, because a bare `ip:port`
        typed into a browser is tried over HTTP — and HTTP against the TLS port
        looks exactly like the server being switched off. The redirector speaks
        HTTP, so it answers, and sends the browser on to the secure page.
        """
        if not self._plain_http_chosen() and not self._redirecting:
            return f"https://{self._ip}:{SECURE_PORT}"
        return f"{self._ip}:{PORT}"

    def _aes_key(self, session_key: str) -> bytes:
        if session_key not in self._aes_cache:
            self._aes_cache[session_key] = _derive_key(session_key)
        return self._aes_cache[session_key]

    def _decrypt(self, token: str, enc_b64: str) -> str | None:
        sk = self._token_keys.get(token)
        if not sk:
            return None
        try:
            return _decrypt(self._aes_key(sk), enc_b64)
        except Exception:
            return None

    # ── callbacks ────────────────────────────────────────────────────────

    def set_wake_callback(self, fn) -> None:
        self._wake_callback = fn

    def set_connect_callback(self, fn) -> None:
        self._connect_callback = fn

    # ── sessions ─────────────────────────────────────────────────────────

    def _token_valid(self, tok: str) -> bool:
        """Is this token live? Expired ones are dropped as they are found,
        which keeps the sweep free and needs no background timer."""
        if not tok:
            return False
        issued = self._tokens.get(tok)
        if issued is None:
            return False
        if time.time() - issued > _TOKEN_TTL_SECONDS:
            self._tokens.pop(tok, None)
            self._token_keys.pop(tok, None)
            return False
        return True

    def _pairing_key_live(self, key: str) -> bool:
        return bool(key) and self._pending_keys.get(key, 0.0) > time.time()

    def _spawn(self, coroutine) -> None:
        """Run a side task, holding the reference asyncio itself does not."""
        task = asyncio.create_task(coroutine)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    # ── broadcast ────────────────────────────────────────────────────────

    async def broadcast(self, msg: dict) -> None:
        self._history.append(msg)
        if len(self._history) > 300:
            self._history = self._history[-300:]
        for ws, token in list(self._clients.items()):
            try:
                if not self._token_valid(token):
                    self._clients.pop(ws, None)
                    await ws.close(code=4001)
                    continue
                await ws.send_json(msg)
            except Exception:
                self._clients.pop(ws, None)

    # ── FastAPI app ───────────────────────────────────────────────────────

    def _build_app(self) -> "FastAPI":
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        _valid = self._token_valid

        @app.middleware("http")
        async def _private_responses(request: Request, call_next):
            # Pairing links carry a one-time key and downloads carry a token:
            # neither belongs in a cache or in another site's Referer header.
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            return response

        def _auth(req: Request) -> bool:
            return _valid(
                req.headers.get("authorization", "").removeprefix("Bearer ").strip()
            )

        def _who(req: Request) -> str:
            """The client address a throttle counts against."""
            return getattr(getattr(req, "client", None), "host", "") or "unknown"

        @app.get("/login", response_class=HTMLResponse)
        async def login_page():
            return HTMLResponse(self._login_html)

        @app.get("/", response_class=HTMLResponse)
        async def index():
            # Auth is handled client-side via sessionStorage bearer token.
            # Server-side header auth can't work here because browser navigations
            # don't send custom headers (location.href doesn't carry Authorization).
            html = self._app_html.replace("__IP__", self._ip).replace(
                "__PORT__", str(PORT)
            )
            return HTMLResponse(html)

        @app.post("/login")
        async def login(req: Request):
            who = _who(req)
            wait = self._throttle.blocked_for(who)
            if wait > 0:
                # 429 rather than 401 on purpose: it tells an honest user why
                # their correct key was refused, and it tells a script that
                # guessing is not working.
                return JSONResponse(
                    {
                        "ok": False,
                        "error": f"Too many attempts. Try again in "
                        f"{int(wait) + 1} seconds.",
                    },
                    status_code=429,
                )
            try:
                body = await req.json()
                entered = str(body.get("pin", "")).strip().upper()
            except Exception:
                return JSONResponse(
                    {"ok": False, "error": "Invalid request."}, status_code=400
                )
            if self._pairing_key_live(entered):
                self._throttle.clear(who)
                del self._pending_keys[entered]  # one-time use
                tok = secrets.token_urlsafe(32)
                self._tokens[tok] = time.time()
                self._token_keys[tok] = entered
                self._aes_key(entered)  # pre-derive & cache
                if self._connect_callback:
                    self._connect_callback()
                self._spawn(
                    self.broadcast(
                        {"type": "sys", "text": "Remote connection established."}
                    )
                )
                # Bearer token in response body — no cookies needed (works on any browser/HTTP)
                return JSONResponse({"ok": True, "token": tok})
            self._throttle.record_failure(who)
            return JSONResponse(
                {"ok": False, "error": "Invalid or expired key"}, status_code=401
            )

        @app.get("/auto-login")
        async def auto_login(req: Request, key: str = ""):
            """QR code target — validates one-time key, creates session, redirects phone."""
            # The same key as /login, so the same limit: without it this route
            # was a way to guess the pairing key as fast as the network allows.
            who = _who(req)
            blocked = self._throttle.blocked_for(who) > 0
            if blocked or not self._pairing_key_live(key):
                if not blocked:
                    self._throttle.record_failure(who)
                return HTMLResponse(
                    status_code=429 if blocked else 401,
                    content="""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width">
<style>
  body{background:#07090f;color:#dde3ed;font-family:sans-serif;
       display:flex;align-items:center;justify-content:center;height:100vh;margin:0;text-align:center}
  h2{color:#f87171;margin-bottom:12px}p{color:#5e6a7e;font-size:14px}
</style></head>
<body><div><h2>Link Expired</h2>
<p>Press <strong style="color:#dde3ed">Remote Control</strong> in JARVIS to get a new QR code.</p>
</div></body></html>""",
                )

            self._throttle.clear(who)
            del self._pending_keys[key]
            tok = secrets.token_urlsafe(32)
            dev_tok = secrets.token_urlsafe(32)
            self._tokens[tok] = time.time()
            self._token_keys[tok] = key
            self._aes_key(key)
            self._device_sessions[dev_tok] = {"session_key": key}

            if self._connect_callback:
                self._connect_callback()
            self._spawn(
                self.broadcast(
                    {
                        "type": "sys",
                        "text": "Remote connection established via QR code.",
                    }
                )
            )

            import json as _json

            payload = _json.dumps(
                {
                    "token": tok,
                    "key": key,
                    "device_token": dev_tok,
                },
                ensure_ascii=True,
            ).replace("<", "\\u003c")
            page = """<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width">
<style>
  body{background:#07090f;color:#dde3ed;font-family:sans-serif;
       display:flex;align-items:center;justify-content:center;height:100vh;margin:0;text-align:center}
  p{color:#5e6a7e;font-size:14px}
</style></head>
<body>
<script>
  const credentials = PAYLOAD_PLACEHOLDER;
  sessionStorage.setItem('jarvis_token', credentials.token);
  sessionStorage.setItem('jarvis_key', credentials.key);
  localStorage.setItem('jarvis_device_token', credentials.device_token);
  setTimeout(() => location.replace('/'), 400);
</script>
<p>Connecting to JARVIS…</p>
</body></html>"""
            return HTMLResponse(page.replace("PAYLOAD_PLACEHOLDER", payload))

        @app.post("/api/device-login")
        async def device_login_ep(req: Request):
            """Return a fresh auth token for a previously paired device token."""
            try:
                body = await req.json()
            except Exception:
                return JSONResponse({"ok": False}, status_code=400)
            dev_tok = (body.get("device_token") or "").strip()
            if not dev_tok or dev_tok not in self._device_sessions:
                return JSONResponse({"ok": False}, status_code=401)
            session_key = self._device_sessions[dev_tok]["session_key"]
            tok = secrets.token_urlsafe(32)
            self._tokens[tok] = time.time()
            self._token_keys[tok] = session_key
            self._aes_key(session_key)
            if self._connect_callback:
                self._connect_callback()
            self._spawn(
                self.broadcast(
                    {"type": "sys", "text": "Known device reconnected automatically."}
                )
            )
            return JSONResponse({"ok": True, "token": tok, "key": session_key})

        @app.post("/api/revoke-devices")
        async def revoke_devices(req: Request):
            """Invalidate all persistent device tokens (admin action)."""
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            # ALSO drop the live tokens, which this did not do.
            #
            # It cleared the remembered devices and left every session those
            # devices had already opened working until the app restarted — so
            # "revoke all devices" revoked nothing anybody was currently using,
            # which is the one case somebody presses it for.
            #
            # The caller's own token is kept, or pressing the button would log
            # out the person who pressed it.
            mine = req.headers.get("authorization", "").removeprefix("Bearer ").strip()
            count = len(self._device_sessions)
            live = len(self._tokens) - (1 if mine in self._tokens else 0)
            self._device_sessions.clear()
            keep = self._tokens.get(mine)
            self._tokens.clear()
            self._token_keys = {k: v for k, v in self._token_keys.items() if k == mine}
            if keep is not None:
                self._tokens[mine] = keep
            # A socket is authorised when it opens; close the ones whose token
            # has just gone, or a revoked phone keeps listening and commanding.
            for ws, tok in list(self._clients.items()):
                if not _valid(tok):
                    self._clients.pop(ws, None)
                    try:
                        await ws.close(code=4001)
                    except Exception:
                        pass
            return JSONResponse({"ok": True, "revoked": count, "sessions_ended": live})

        @app.post("/api/command")
        async def command(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            body = await req.json()
            token = req.headers.get("authorization", "").removeprefix("Bearer ").strip()
            enc = body.get("enc", "")
            if enc:
                text = self._decrypt(token, enc)
                if text is None:
                    return JSONResponse({"error": "Decryption failed"}, status_code=400)
            else:
                text = (body.get("text") or "").strip()
            if text:
                await self._command_queue.put(text)
                if self._wake_callback:
                    self._wake_callback()
            return JSONResponse({"ok": True})

        @app.post("/api/wake")
        async def wake_ep(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            if self._wake_callback:
                self._wake_callback()
            return JSONResponse({"ok": True})

        # ── Phone mic real-time audio → Gemini Live ──────────────────────────

        @app.websocket("/ws/phone-audio")
        async def phone_audio_ws(websocket: WebSocket, token: str = ""):
            tok = token.strip()
            if not _valid(tok):
                await websocket.close(code=4001)
                return
            await websocket.accept()
            self._spawn(
                self.broadcast({"type": "sys", "text": "Phone microphone live."})
            )
            try:
                while True:
                    data = await websocket.receive_bytes()
                    if not _valid(tok):
                        await websocket.close(code=4001)
                        break
                    try:
                        self._phone_audio_queue.put_nowait(
                            {"data": data, "mime_type": "audio/pcm"}
                        )
                    except asyncio.QueueFull:
                        pass  # drop frame rather than block
            except WebSocketDisconnect:
                pass
            finally:
                self._spawn(
                    self.broadcast({"type": "sys", "text": "Phone microphone stopped."})
                )

        # ── File sharing ──────────────────────────────────────────────────────

        def _safe_filename(raw: str) -> str:
            name = Path(raw).name  # strip path components
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ")
            return name or "upload"

        if _UPLOAD_OK:

            @app.post("/api/upload")
            async def upload_file(req: Request, file: UploadFile = FastAPIFile(...)):
                if not _auth(req):
                    return JSONResponse({"error": "Unauthorized"}, status_code=401)

                safe = _safe_filename(file.filename or "upload")
                dest = self._uploads_dir / safe
                stem, suffix = Path(safe).stem, Path(safe).suffix
                counter = 1
                while dest.exists():
                    dest = self._uploads_dir / f"{stem}_{counter}{suffix}"
                    counter += 1

                size = 0
                max_bytes = MAX_UPLOAD_MB * 1024 * 1024
                try:
                    with open(dest, "wb") as fout:
                        while True:
                            chunk = await file.read(65536)
                            if not chunk:
                                break
                            size += len(chunk)
                            if size > max_bytes:
                                fout.close()
                                dest.unlink(missing_ok=True)
                                return JSONResponse(
                                    {
                                        "error": f"File too large (max {MAX_UPLOAD_MB} MB)"
                                    },
                                    status_code=413,
                                )
                            fout.write(chunk)
                except Exception as exc:
                    try:
                        dest.unlink(missing_ok=True)
                    except Exception:
                        pass
                    return JSONResponse(
                        {"error": "Upload failed. Please retry."}, status_code=500
                    )

                self._spawn(
                    self.broadcast(
                        {
                            "type": "file_received",
                            "name": dest.name,
                            "size": size,
                            "saved_to": str(self._uploads_dir),
                        }
                    )
                )
                return JSONResponse({"ok": True, "name": dest.name, "size": size})

        else:

            @app.post("/api/upload")
            async def upload_unavailable(req: Request):
                return JSONResponse(
                    {"error": "File uploads require: pip install python-multipart"},
                    status_code=503,
                )

        @app.get("/api/files")
        async def list_files(req: Request):
            if not _auth(req):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            files = []
            try:
                for f in sorted(
                    (p for p in self._uploads_dir.iterdir() if p.is_file()),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                ):
                    files.append({"name": f.name, "size": f.stat().st_size})
            except Exception:
                pass
            return JSONResponse({"files": files})

        @app.get("/uploads/{filename}")
        async def download_file(filename: str, token: str = ""):
            # Auth via query param — browser <a download> can't send custom headers
            tok = token.strip()
            if not _valid(tok):
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
            safe = Path(filename).name
            if (
                not safe
                or safe in (".", "..")
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,179}", safe)
            ):
                return JSONResponse({"error": "Not found"}, status_code=404)
            # Resolve only entries already enumerated inside the uploads folder.
            # Never use the raw request value as a filesystem path operand.
            candidate = next(
                (
                    entry
                    for entry in self._uploads_dir.iterdir()
                    if entry.name == safe and not entry.is_symlink() and entry.is_file()
                ),
                None,
            )
            if candidate is None:
                return JSONResponse({"error": "Not found"}, status_code=404)
            path = candidate.resolve(strict=True)
            if path.parent != self._uploads_dir.resolve():
                return JSONResponse({"error": "Not found"}, status_code=404)
            return FileResponse(str(path), filename=safe)

        @app.websocket("/ws")
        async def ws_ep(websocket: WebSocket, token: str = ""):
            tok = token.strip()
            if not _valid(tok):
                await websocket.close(code=4001)
                return
            await websocket.accept()
            self._clients[websocket] = tok
            for entry in self._history[-50:]:
                try:
                    await websocket.send_json(entry)
                except Exception:
                    break
            try:
                while True:
                    data = await websocket.receive_json()
                    if not _valid(tok):
                        await websocket.close(code=4001)
                        break
                    if data.get("type") == "command":
                        enc = data.get("enc", "")
                        t = (
                            self._decrypt(tok, enc)
                            if enc
                            else (data.get("text") or "").strip()
                        )
                        if t:
                            await self._command_queue.put(t)
                            if self._wake_callback:
                                self._wake_callback()
            except WebSocketDisconnect:
                pass
            finally:
                self._clients.pop(websocket, None)

        return app

    # ── serve ─────────────────────────────────────────────────────────────

    def start(self, loop: asyncio.AbstractEventLoop, timeout: float = 8.0) -> str:
        """Start listening if it is not already; "" or why it cannot.

        Called from the interface thread when the user opens REMOTE CONTROL, so
        nothing is exposed to the network before somebody asks for it. Waits
        briefly, because the QR code must not be shown for a dead address.
        """
        with self._start_lock:
            running = self._start_future is not None and not self._start_future.done()
            if not running and not self._stopping:
                self._bind_error = ""
                self._settled.clear()
                self._start_future = asyncio.run_coroutine_threadsafe(
                    self.serve(), loop
                )
        if not self._settled.wait(timeout):
            return "the secure connection is still being prepared — try again"
        return self._bind_error

    def _port_free(self, port: int) -> bool:
        # No SO_REUSEADDR. On Windows that option lets a second socket bind a
        # port another socket already holds — which is exactly the condition
        # being tested for, so setting it made the probe always succeed.
        with socket.socket() as probe:
            try:
                probe.bind((self._ip, port))
            except OSError:
                return False
        return True

    async def _announce_when_listening(self, server) -> None:
        while self._server is server and not server.started and not server.should_exit:
            await asyncio.sleep(0.02)
        self._settled.set()

    async def _serve_redirector(self) -> None:
        """A plain-HTTP listener whose only job is to send people to HTTPS.

        THE PROBLEM THIS SOLVES, WHICH LOOKED LIKE THE SERVER BEING DOWN
            Type `192.168.1.108:8000` into a phone browser and it tries HTTP.
            The TLS server accepts the connection, finds no handshake and
            closes it — which Chrome reports as "This site can't be reached,
            192.168.1.108 refused to connect". The server is running perfectly
            and the user is told it is off.

            The port that used to sit here was a SECOND HTTPS server, added on
            the belief that browsers upgrade a bare `ip:port` to https. Some
            do. Android Chrome does not, so the second port had exactly the
            same failure as the first.

        So this speaks HTTP, and answers everything with a redirect to the same
        path on the HTTPS port. Typing the address by hand now works, which is
        what people do when a QR code is inconvenient.
        """
        from fastapi.responses import RedirectResponse

        bounce = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @bounce.get("/{path:path}")
        async def _to_https(path: str, request: Request):
            # Only redirect known dashboard routes; never reflect arbitrary
            # client-controlled paths into a Location header.
            allowed = {"", "index.html", "static", "api", "uploads", "ws"}
            first = path.split("/", 1)[0]
            if first not in allowed:
                return JSONResponse({"error": "Not found"}, status_code=404)
            query = request.url.query
            location = f"https://{self._ip}:{SECURE_PORT}/"
            if path:
                location += "/".join(
                    urllib.parse.quote(segment, safe="") for segment in path.split("/")
                )
            if query:
                location += "?" + query
            return RedirectResponse(location, status_code=307)

        cfg = uvicorn.Config(bounce, host=_bind_host(self._ip), port=PORT, log_level="warning")
        print(
            f"[Dashboard] Type by hand:  {self._ip}:{PORT}  "
            f"(sends you to the secure page)"
        )
        server = uvicorn.Server(cfg)
        self._redirect_server = server
        if self._stopping:
            server.should_exit = True
        try:
            await server.serve()
        except SystemExit:
            print(f"[Dashboard] Port {PORT} was taken; use the QR code instead.")
        finally:
            self._redirecting = False

    async def serve(self) -> None:
        """Listen until shutdown. Failures are left in ``_bind_error``."""
        try:
            await self._serve()
        except (Exception, SystemExit) as exc:  # uvicorn exits on a lost port
            self._bind_error = f"the dashboard stopped ({type(exc).__name__})"
            print(f"[Dashboard] {self._bind_error}")
        finally:
            self._server = None
            if self._redirect_server is not None:
                self._redirect_server.should_exit = True
            self._settled.set()

    async def _serve(self) -> None:
        if not _DEPS_OK:
            self._bind_error = "fastapi or uvicorn is not installed"
            print("[Dashboard] fastapi/uvicorn not installed — dashboard disabled.")
            print(
                "[Dashboard] Run:  pip install fastapi 'uvicorn[standard]' cryptography"
            )
            return

        self._ip = _local_ip()  # the network may have changed since launch

        # Only CHECKS — see report_network_access for why it never asks for
        # administrator rights. In a thread: reading the rules takes a second.
        asyncio.get_running_loop().run_in_executor(
            None, report_network_access, PORT, SECURE_PORT
        )

        plain = self._plain_http_chosen()
        if not plain and not await asyncio.to_thread(_ensure_certs):
            # Fail closed. This channel can act on the computer; serving it in
            # clear because a certificate could not be made would remove the
            # protection exactly when nobody is looking.
            self._bind_error = (
                "a security certificate could not be created, so remote access "
                "was not started"
            )
            print(f"[Dashboard] {self._bind_error}")
            return

        port = PORT if plain else SECURE_PORT
        # uvicorn exits the process when a port is busy, and under pythonw.exe
        # there is no console to say so. Asking first turns that into a sentence.
        if not self._port_free(port):
            self._bind_error = (
                f"port {port} is already in use — another program, or another "
                f"copy of JARVIS, has it. Close it and try again"
            )
            print(f"[Dashboard] {self._bind_error}")
            return

        if plain:
            print(
                "[Dashboard] WARNING: plain HTTP was chosen in the settings. "
                "Commands and access tokens cross your network unencrypted."
            )
            tls = {}
        else:
            certs = PATHS.config_dir / "certs"
            tls = {
                "ssl_keyfile": str(certs / "jarvis.key"),
                "ssl_certfile": str(certs / "jarvis.crt"),
            }
            # Optional: only for an address typed by hand.
            self._redirecting = self._port_free(PORT)
            if self._redirecting:
                self._redirect_task = asyncio.create_task(self._serve_redirector())

        server = uvicorn.Server(
            uvicorn.Config(
                self.app, host=_bind_host(self._ip), port=port, log_level="warning", **tls
            )
        )
        self._server = server
        if self._stopping:
            server.should_exit = True
        self._spawn(self._announce_when_listening(server))
        print(f"[Dashboard] {self.get_url()}")
        await server.serve()

    def request_shutdown(self) -> None:
        """Signal both dashboard listeners to stop; safe to call repeatedly."""
        self._stopping = True
        for server in (self._server, self._redirect_server):
            if server is not None:
                try:
                    server.should_exit = True
                except Exception:
                    pass
