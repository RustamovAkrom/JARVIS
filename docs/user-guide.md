# User guide

[Main page](../README.md)

This guide describes the new window, which the Windows installer brings. The previous window is still there: `jarvis classic`.

- [The first start](#the-first-start)
- [Everyday use](#everyday-use)
- [Settings](#settings)
- [What JARVIS may do](#what-jarvis-may-do)
- [Updates](#updates)
- [Your data](#your-data)
- [Security and privacy](#security-and-privacy)
- [When something does not work](#when-something-does-not-work)

## The first start

JARVIS greets you and leads through a few steps:

1. **Who answers.** Gemini is recommended. For every choice you see how to get a key or start a program on your computer. JARVIS tries the model for real and keeps it only when it answered.
2. **Terms and language.** English, Russian or Uzbek.
3. **Microphone.** Choose it, press **Test** and say a few words. You can also go on without a test.
4. **Voice.** Press ▶ to hear one. This step comes with Gemini only; other models speak with a voice of your computer. The first time you hear a voice, it is one small request to Google.
5. **What JARVIS may do on the computer.** A table shows for each choice what is allowed, asked about and refused.
6. **What JARVIS shall do for you.** Untick what you do not need. Accounts such as mail and calendar are connected later under **Settings → Plugins**.
7. **First steps.** Four parts with two examples each. Press one and its part is marked as done. More pages follow. You can open them again from the icon beside the clock.

Nothing is final: all of it can be changed in the settings.

## Everyday use

### The drop

Its face shows what it is doing.

| It looks | It is |
|---|---|
| Awake; the surface follows your voice | Listening |
| Up and from side to side, whirling | Thinking |
| At you, swinging with its voice | Speaking |
| Eyes closed | Sleeping |
| Grey | Without the microphone, or not connected |

- **Press it** once to turn the microphone off and on, or to wake it. **Press it twice** to open the window.
- **Drop a file on it**, or press the paper clip in the window. Then say what to do with the file.
- **Pull it** to any place on the screen. It stays there. At first the panel hangs in the middle of the upper edge; near that edge it takes hold again.
- **`Esc`** stops an answer, then hides a message, then folds the window into the drop.
- **The icon beside the clock** calls JARVIS back, silences it, stops everything, opens the settings or the tour, and closes it.

### Agent or chat

The button with the speech bubble in the panel turns between two looks. JARVIS remembers your choice.

- **Agent**, at first: only the drop, the line to type in and the buttons. Answers are spoken, not shown. Questions that need your approval and failures still appear. When an answer could not be spoken, the speech bubble gets a dot.
- **Chat**: the conversation as a small window that grows with what is said and then scrolls. All conversations are under **More → Chats and tasks**.

### Ways to talk

Speak or type. Under **Settings → Voice & Audio** you can switch on a wake word or a key for push to talk. Under **Settings → General** JARVIS can also open with a double clap, even while it is closed; [more about the clap](CLI.md#double-clap-listener-lifecycle).

**Speak while JARVIS speaks.** Off at first: switch on **Interrupt by voice** in **Voice & Audio**, best with headphones, because noise and other voices can stop him too. He then falls silent and listens. Correct him, ask something else, or say that he should go on. This also works while he does something on the screen: say what should be different, or tell him to wait. If you take the mouse, he waits until you have finished. Other voices in the room can stop him too; switch it off with **Interrupt by voice** in **Settings → Voice & Audio**.

**The wake word.** While it is on, JARVIS sleeps and nothing you say leaves the computer until it hears the word.

- “Hey Jarvis” works at once, but it is heard as it is said in English. For another language or another name press **Record my own words** and say them three times. Two or three words work better than one short one.
- **Try the wake word** tells what went wrong: no sound, no speech, or speech without the word.
- If JARVIS does not hear you, choose the sensitivity **High**; if it wakes by itself, **Low**.
- You can also wake it by pressing the drop or by typing. You choose after how much silence it sleeps again.

### On your screen

Say “write *hello* over all windows”, “circle the Save button” or “show me with an arrow where to click”. JARVIS draws it over everything; you can go on clicking through it. It goes away by itself after 12 seconds, or say “keep it for five minutes” or “take it away”. On Windows.

### Panels

Ask to see something, and a window with live figures, a map or a text comes out of the drop. Move it, stretch it, pin it above the others. Say “arrange the windows” or “close all windows” when there are too many.

### Holo Desk and 3D models

Say “open the holo desk”: panels float over the picture of your camera, and you move them with your hands. The window of JARVIS goes into the drop at the top and comes back when the desk closes.

Say “build a robot in 3D”, or name anything else. Turn the model with a pinch or the mouse inside it, come closer with the mouse wheel, press a part to choose it. Then say what to change: “make this red”, “give it wings”, “take that back”. “Save the model as a file” puts an `.obj` file on the desktop for 3D programs and printers. The models are made of simple shapes, so they are recognisable, not lifelike.

### Lessons

Ask how something works, and JARVIS draws it step by step while it explains. You can stop it, go back, or ask for it simpler or in more detail. The drawings are its own and simplified. Under a picture that it found stands where it is from.

### Tasks, reminders and chats

Longer work runs in the background while you do yours. Everything is in the list behind the button with ticks: running tasks, reminders, repeated jobs and earlier chats.

### Copied text

Copy a text in any program, and buttons appear beside the pointer: fix, shorten, translate, explain, reply. Until you press one, the text goes nowhere. Switch it off under **Settings → General**, or say “turn off quick actions”.

## Settings

| Page | What is there |
|---|---|
| **General** | Language, country, theme, accent colour, glass, size, sounds, morning brief, double clap, start at sign-in |
| **Assistant** | Names, voice, character, length of answers, your own instructions, camera |
| **AI Providers** | The model, its key, and **Choose another model step by step** |
| **Voice & Audio** | Microphone, speaker, wake word, push to talk, interrupting by voice |
| **Security & Permissions** | Computer control, connecting a phone, rules for single programs |
| **Schedules** | What repeats, and quiet hours |
| **Memory** | Saved facts and stored conversations; look at them and delete them |
| **Connected Apps** | GitHub, Google Calendar, Telegram and MCP servers; [more](connected_apps.md) |
| **Plugins** | Switch plugins on and set them up; [the list](plugins.md) |
| **About JARVIS** | Version, updates, logs, reporting a problem |

## What JARVIS may do

**Settings → Security & Permissions → Computer control**

| Choice | Meaning |
|---|---|
| **Off** | JARVIS answers and reads, and changes nothing on the computer |
| **Ask first** | It asks before it uses the mouse and the keyboard, and names the program. One answer holds until your next request |
| **Allow everything** | It does not ask for those, for an hour at most. Then it asks first again |

Whatever you choose:

- Risky, deleting and privileged actions are confirmed in the JARVIS window on this computer. No phone or Telegram chat can do it for you.
- An approval covers one run with exactly the arguments that were shown, unless you allow it until you lock or quit.
- Permissions are looked at again at the moment when an approved action begins.

**Stop everything** ends all that JARVIS is doing: `Ctrl+Alt+F9` on Windows, the octagon button, or the words “stop everything”.

## Updates

An installed JARVIS looks for a new version a minute after it starts and every four hours. It downloads it in the background, usually only the difference, and says when it is ready. It is put in place by **Restart now** or at the next start. Keys, chats and memory are not touched.

**Settings → About JARVIS → Automatic updates** offers *Install by itself*, *Only tell me* and *Off*.

A copy that runs from source tells you about a new version but cannot install it: use `git pull`.

**From a version before 2.0:** your data used to lie inside the program's own folder. It is moved out by itself when 2.0 is installed or an update arrives.

## Your data

| System | Folder |
|---|---|
| Windows | `%LOCALAPPDATA%\JARVIS-data\` |
| macOS | `~/Library/Application Support/JARVIS/` |
| Linux | `$XDG_DATA_HOME/JARVIS/` or `~/.local/share/JARVIS/` |

On Windows the program itself is in `%LOCALAPPDATA%\JARVIS\`. Uninstalling deletes that folder and leaves your data.

| Inside | |
|---|---|
| `config/` | Settings and credentials |
| `memory/` | Saved memory and conversations |
| `databases/`, `tasks/` | Reminders, tasks and their results |
| `plugins/` | Plugins that you added, and their data |
| `lectures/` | Lectures recorded on this computer |
| `logs/`, `cache/` | Diagnostics, and models or browsers that were downloaded |

Copy the folder to back it up, and keep the copy private. The keys of the models are protected and open only for the same user on the same computer, so enter them again on another one. Keys and tokens that you enter for **plugins** are not protected in this way yet: whoever can read `config/` can read them. Chats and long-term memory are kept apart: deleting one does not delete the other.

### Separate profiles

| Variable | Meaning |
|---|---|
| `JARVIS_PROFILE=<name>` | A separate profile with that name |
| `JARVIS_PROFILE_DIR=<path>` | A separate profile in that folder. `JARVIS_DATA_DIR` is an older name for it |
| `JARVIS_PROFILE=shared` | The shared folder for data |
| `DEBUG=true` | From source only: data is kept in the checkout |

A separate profile starts empty. JARVIS copies nothing into it: no keys, accounts, chats, memory, reminders or browser logins. It also ignores keys in the `.env` of the checkout.

## Security and privacy

### What leaves the computer

With a cloud model, what you say, type and show can be sent to that service: text, sound, pictures, the screen when you ask about it, files, and results of tools. The wake word is recognised on your computer.

With a model on your computer, local speech recognition and a local voice, these three stay with you. Searching the web, connected apps, remote access and some plugins still use the network.

### Plugins, skills and apps

They are together under **Settings → Plugins**, or behind the three dots of the window. *Apps* are your accounts, *Skills* are instructions that JARVIS follows for a kind of work, *Plugins* are programs. Press **Add** for a skill of your own, a folder with a `SKILL.md`, an MCP server or a plugin.

### Plugins and MCP servers

Plugins that come with JARVIS run inside it. Plugins that you add run in a process of their own, with a time limit, and ask before they run. This is **not** a complete sandbox: they still run as your user and can reach your files and the network. MCP servers are programs of others. Before you switch one on, look at its source or publisher, at the rights it asks for, and at what it reads, stores and sends. [How it works](ARCHITECTURE.md#plugins-in-a-process-of-their-own)

### Phone

The dashboard for a phone starts only when you connect one, under **Settings → Security & Permissions → Phone**. The phone must be in the same network and is paired with a code. The connection uses HTTPS with a certificate made on your computer, so the phone warns once; compare the SHA-256 with the one in the JARVIS log before you accept it. Without HTTPS, commands and access tokens travel unencrypted. Do not open the dashboard to the internet.

### Telegram

Telegram Remote is a plugin that answers only to chats on your list. Protect the token of the bot and keep the list short. A chat can approve only low and medium risk actions that it asked for itself, with `/approve CODE`. Everything above that waits for someone at the computer. `/deny` cancels the waiting action, whatever its risk.

## When something does not work

| What you see | What helps |
|---|---|
| Windows warns about the installer | It is not signed yet. **More info → Run anyway**, if you downloaded it from the [releases of this project](https://github.com/RustamovAkrom/JARVIS/releases) |
| JARVIS does not hear you | See whether the drop is grey. Check the microphone under **Voice & Audio** and the permission in Windows |
| “Quota” or error 429 | The free limit of the model is used up. Wait, or choose another model; see [Gemini](gemini.md#common-errors) |
| It talks but does nothing | See **Computer control**. Some models cannot use tools; JARVIS says so |
| A model on the computer does not answer | See [other and local models](local-llm.md#troubleshooting) |
| A plugin is missing or fails | Its description in the [list](plugins.md) says what it needs |
| The browser cannot be controlled | From source: `python -m playwright install chromium firefox` |
| Something else | `jarvis doctor` checks the parts. The logs are under **About JARVIS** |

Report a problem in the [Issues](https://github.com/RustamovAkrom/JARVIS/issues). Everybody can read what is written there, so take out keys, codes and private things first.
