# JARVIS command line

The desktop application and its command-line interface use the same `JARVIS.exe`. Running it without arguments opens the normal desktop interface. CLI commands are dispatched before the GUI and AI runtime are loaded.

## Listener lifecycle

```powershell
# Start double-clap listening in the background.
# It keeps running after this PowerShell/Terminal window is closed.
.\JARVIS.exe clap start

# Check status (human-readable or JSON).
.\JARVIS.exe clap status
.\JARVIS.exe clap status --json

# Stop, restart, or keep the listener attached to this terminal.
.\JARVIS.exe clap stop
.\JARVIS.exe clap restart
.\JARVIS.exe clap start --foreground

# Ctrl+C stops a foreground listener.
```

## Sign-in startup

Autostart is opt-in and independent from the listener's current running state.

```powershell
.\JARVIS.exe clap autostart status
.\JARVIS.exe clap autostart enable
.\JARVIS.exe clap autostart disable
```

## Listener configuration

```powershell
.\JARVIS.exe clap config show
.\JARVIS.exe clap config set --claps 2 --sensitivity normal
.\JARVIS.exe clap config set --claps 1 --sensitivity high --no-greet
.\JARVIS.exe clap config set --notify-heard
.\JARVIS.exe clap config set --level 0.42
.\JARVIS.exe clap config set --reset-level
.\JARVIS.exe clap config reset
```

`--claps` accepts `1` or `2`. Sensitivity is `low`, `normal`, or `high`. `--level` accepts a learned microphone threshold from 0 to 1; `--reset-level` removes it.

## Help and version

```powershell
.\JARVIS.exe --help
.\JARVIS.exe clap --help
.\JARVIS.exe clap config --help
.\JARVIS.exe --version
```

On Windows, run these commands from the installed JARVIS application folder (the `current` directory) or use the full path to `JARVIS.exe`. The listener writes diagnostics to the JARVIS user-data `logs/clap_listener.log` file.
