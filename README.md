<p align="center">
  <img src="docs/images/banner.png" alt="JARVIS, a drop of coloured glass with two bright eyes, and how it looks while listening, thinking, speaking and sleeping" width="100%">
</p>

<p align="center">
  <strong>Talk to your computer, and it does the work.</strong><br>
  An open-source desktop assistant with a voice, eyes for your screen and hands for your programs.
</p>

<p align="center">
  <a href="https://github.com/RustamovAkrom/JARVIS/releases/latest"><img src="https://img.shields.io/github/v/release/RustamovAkrom/JARVIS?display_name=tag&sort=semver&label=Download" alt="Latest release"></a>
  <a href="https://github.com/RustamovAkrom/JARVIS/actions/workflows/release.yml?query=branch%3Amain"><img src="https://github.com/RustamovAkrom/JARVIS/actions/workflows/release.yml/badge.svg?branch=main" alt="Tests and release"></a>
  <img src="https://img.shields.io/badge/Window-Rust-dea584?logo=rust&logoColor=white" alt="The window is written in Rust">
  <img src="https://img.shields.io/badge/Core-Python-3776AB?logo=python&logoColor=white" alt="The core is written in Python">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="MIT License"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#what-you-can-say">What you can say</a> ·
  <a href="#you-are-in-charge">Safety</a> ·
  <a href="#macos-linux-and-source">macOS, Linux and source</a> ·
  <a href="#documentation">Documentation</a>
</p>

---

JARVIS lives on your desktop as a small drop of glass. Speak to it or type; its windows are in English, Russian and Uzbek. It opens programs, reads the screen, shows live panels, explains things with drawings, remembers and reminds. Pull it wherever you like; it stays out of the way until you need it.

## Install

**Windows, 64-bit**

1. Download `JARVIS-stable-Setup.exe` from the [latest release](https://github.com/RustamovAkrom/JARVIS/releases/latest).
2. Run it. The installer is not signed yet, so Windows may show a blue SmartScreen window: **More info → Run anyway**.
3. Follow the first start: choose who answers, agree to the terms, pick a language, and decide what JARVIS may do on the computer.

You need a model to talk to. **Google Gemini** is the recommended one: it hears and speaks by itself, and its key from [Google AI Studio](https://aistudio.google.com/apikey) has a free plan with limits. ChatGPT, Claude, Grok, DeepSeek and others work with their own keys, and **Ollama** or **LM Studio** run a model on your computer without any key. The first start shows the steps for each and tries the model before it saves anything.

After that JARVIS **updates itself**: it downloads new versions in the background and puts them in place at the next start. You can change this under **Settings → About JARVIS**.

> The processor must support SSE4.1, which all common ones of the last ten years do. [Details](docs/architecture/native-dependency-compatibility.md)

## What you can say

| | For example |
|---|---|
| **Work on the computer** | “Open the calculator.” · “Turn the sound down a little.” · “What is on my screen now?” · “Open the Windows settings yourself and turn on the dark theme.” |
| **Show it in windows** | “Show how the computer is doing.” · “Show the weather in Tashkent.” · “Show what takes up space on the disk.” · “Arrange the windows.” |
| **Explain with pictures** | “Explain with drawings how a car engine works.” · “Give me a quiz about space.” |
| **Remember, and work meanwhile** | “Remind me in 10 minutes to take a break.” · “Tell me the weather every morning at 9.” · “Find out in the background which laptops are praised now.” |
| **Messages and files** | “Write to Anna on Telegram: I will be there at six.” · “Send Anna the last downloaded file.” |

Copy a text in any program, and small buttons appear beside the pointer: fix, shorten, translate, explain, reply. The text goes nowhere until you press one.

There is more in the [user guide](docs/user-guide.md), and 49 optional [plugins](docs/plugins.md), from a disk map to a printer control.

## You are in charge

- **One setting for the computer:** *Off*, *Ask first* or *Allow everything*. The last one ends by itself after an hour at most.
- **Risky actions ask first**, on this computer, with a button: deleting, sending, running code, shutting down. No model, web page or Telegram message can press it.
- **Stop everything** at once with `Ctrl+Alt+F9` in any program, with the octagon button, or by saying it.
- **Your settings, chats and memory are kept on your computer**, and the keys of the models are protected by the system.
- **Be aware:** with a cloud model, what you say and show goes to that service. Details are under [Security and privacy](docs/user-guide.md#security-and-privacy).

## Platforms

| System | State |
|---|---|
| **Windows** | The installer with the new window, and the most features |
| **macOS** | From source, with the previous window. Needs the Accessibility and Screen Recording permissions |
| **Linux, X11** | From source, with the previous window. Some features need tools of the distribution |
| **Linux, Wayland** | From source, with limits: Wayland does not let programs see or control each other |

The tests run on all three systems, but a passed test is no promise about every real desktop.

## macOS, Linux and source

Needs Python 3.12 or newer; 3.14 is recommended.

```bash
git clone https://github.com/RustamovAkrom/JARVIS.git
cd JARVIS
python3.14 -m venv .venv
.venv/bin/python setup.py
```

Open a new terminal and run `jarvis`. For Windows and for the new window in Rust see [Development](docs/development.md#run-from-source).

## Documentation

| Page | What is in it |
|---|---|
| [User guide](docs/user-guide.md) | The first start, everyday use, settings, updates, your data, privacy, when something does not work |
| [Gemini](docs/gemini.md) | The key, limits, common errors |
| [Other and local models](docs/local-llm.md) | ChatGPT, Claude, Ollama, LM Studio and more; hearing and speaking without Gemini |
| [Plugins](docs/plugins.md) | All 49, how to switch them on, how to write one |
| [Connected Apps](docs/connected_apps.md) | GitHub, Google Calendar, Telegram and MCP servers |
| [Command line](docs/CLI.md) | `jarvis doctor`, the double clap, start at sign-in |
| [Architecture](docs/ARCHITECTURE.md) | The window, the core, and how a tool is run |
| [Development](docs/development.md) | Source, tests, adding a tool, how a release is made |

## Take part

Ideas and problems belong in the [Issues](https://github.com/RustamovAkrom/JARVIS/issues). Please name your system, the version, the model you use and the steps, and look through a log before you attach it: it may hold private things. Before a pull request read [Development](docs/development.md).

JARVIS is made by [Akrom Rustamov](https://akrom-rustamov.vercel.app/) and distributed under the [MIT License](LICENSE).
