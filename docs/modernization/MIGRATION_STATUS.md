# Migration status

Updated 2026-12-26. **Version 2 is in `main` (pull request 105): one installer for Windows with the new window and the core. The previous window stays until the new one replaces all of it.** Results of each step are in `PHASE_2_PLAN.md`.

## Confirmed bugs

| ID | Bug | Evidence | How confirmed |
| --- | --- | --- | --- |
| B1 | Two copies of JARVIS can run at once on Windows. Both processes become "primary", so shared files, microphone and ports are contested. | `core/single_instance.py:29` | Two processes, same endpoint name, both primary |
| B2 | Even when a second launch does reach the first, the window is not restored: it sends a literal `SHOW\n` (escaped) that never equals `SHOW`. | `core/single_instance.py:61` | Received bytes inspected; signal did not fire |
| B3 | Presence cannot detect idle time on Windows. A later `import ctypes.util` makes `ctypes` local, the error is swallowed and the result is always `None`. | `core/presence.py:35`, `:57` | Executed |
| B4 | Firewall setup on Linux uses an undefined `port`. | `dashboard/server.py:599-651` | Static analysis and reading |
| B5 | Browser new-tab retry raises `NameError` while reporting a failure, hiding the original error. | `actions/browser_control.py:875` | Static analysis and reading |
| B6 | A test has a fixed date (2026-12-20) and has failed since that day passed. It will block CI and therefore releases. | `tests/test_flight_finder_validation.py:49` | Executed |

Also to review: dashboard and session tasks created without a stored reference (12 reported by Ruff `RUF006`), and the shadowed `core/connected_apps.py`.

B1 to B6 are fixed, each with a regression test. Run against the original code, 7 of those tests fail.

## Phase 2 changes

| Area | Now | Code |
| --- | --- | --- |
| Interface | The core uses only what `UiPort` declares; the Qt window implements it | `core/ui_port.py`, `gui/app/main_window.py` `JarvisUI` |
| Start without Qt | `python -m jarvis_core`. In the terminal it cannot approve actions; the new window can | `jarvis_core/` |
| Allow until I lock or quit | One chat, plugin or connected tool, one hour at most (Windows) | `core/trust.py`, `core/system/lock.py` |
| Stop everything | One stop for all that JARVIS is doing; `Ctrl+Alt+F9` on Windows | `core/stop.py`, `core/system/shortcut.py` |
| Computer control | One setting, Off, Ask or On; old settings converted with a copy, see `PHASE_2_PLAN.md` | `memory/computer_control.py` |
| One copy per profile | A kernel lock on every system, shared by the window and the console | `core/instance_lock.py`, `core/single_instance.py` |
| Chat history | Moved out of the window code; same file, same format | `core/chat_store.py` |

Defects found and fixed in Phase 2:

| ID | Defect | Found by |
| --- | --- | --- |
| B7 | A newly connected application was not offered to the running conversation: the callback never reached the window | Comparing uses with the interface |
| B8 | On Linux two copies could both be the first on one profile | Branch CI, reproduced on Ubuntu |
| B9 | On Linux without the PortAudio library JARVIS never connected | Test without Qt on Ubuntu |
| B10 | Without a microphone or speaker JARVIS reconnected endlessly | Test without Qt |
| B11 | An answer identical to the previous one was not shown for typed messages | Test without Qt |
| B12 | With the microphone muted in the system, JARVIS showed LISTENING and never said that it hears nothing | `test_mic_check.py` |
| B13 | A refused restart, shutdown, lock or Wi-Fi change was reported as done | `test_system_power.py` |
| B14 | A failure while reading the computer's state ended the conversation and forced a reconnect | `test_supervisor.py` |
| B15 | The Telegram bridge could not open a connection (introduced in phase 1) | `test_tool_gateway.py` |
| B16 | Telegram pictures, tools of connected apps and the flight search went past the central tool policy | `test_tool_gateway.py` |
| B17 | A separate profile received copies of the real keys, connected accounts, chats, memory and browser logins | `test_profile_isolation.py` |
| B18 | In a separate profile, code that asks `core/paths.py` and the background task engine still used the data beside the program | `test_profile_isolation.py` |
| B19 | `JARVIS_PROFILE=<name>` did nothing when `DEBUG=true`: the run used the real data | `test_profile_isolation.py` |
| B20 | `python -m providers._tests` rewrote the real `config/api_keys.json` | Now runs in its own temporary profile |
| B21 | A message typed while JARVIS was muted and its session had expired was lost | `test_live_session.py` |
| B22 | In the same situation JARVIS did not close | `test_live_session.py` |
| B23 | A message typed in the first seconds of the start was lost | `test_headless_core.py` |
| B24 | Started by the new window on Windows, the core hung when it ran a plugin that a person had added | `test_headless_core.py` |
| B25 | A window title chosen by the model could run any PowerShell command | `test_computer_setting.py` |
| B26 | The screen agent could not do a single step: every request to the model failed before it was sent | `test_screen_agent_requests.py` |
| B27 | The weather panel opened, but the model got no numbers to say ("the facts could not be written") | `test_panels.py` |
| B28 | Open: about 200 Russian texts of the Qt window are only question marks (`locales/ui/ru.json`, since `da77e38`). Two that the new settings show are repaired | `test_settings_list.py` for the texts of the new settings |
| B29 | The chosen camera and the PIN of the input lock were never saved: both used a function that did not exist | `test_camera_settings.py` |
| B30 | The orb and the panels could not be moved on Windows: the toolkit has no such call there and says nothing | By hand on a hidden desktop: Windows reports the start of the move |
| B31 | With the new window Holo Desk, the boards of plugins, video, pictures and the quiz did not appear; the video was even reported as playing | `test_stage.py`, `test_ipc_gateway.py` |
| B32 | Stock prices: "previous close" was a month old, and the 50-day average was made of one month | `test_trading_numbers.py` |
| B33 | Interrupting JARVIS when only the last sound was left swallowed the next answer | `test_stop.py` |
| B34 | Speech from the room could end JARVIS: a spoken goodbye is now asked about once. Told to switch off, he does it without a question, by the owner's wish of 2026-12-28 | `test_stop.py` |
| B35 | Holo Desk claimed to show another 3D model but has only one without a file | `test_lessons.py` |
| B36 | A thin line stood above every floating card on Windows | By hand on a hidden desktop |
| B37 | Tasks started by the `background_tasks` tool are kept by a second engine that no window showed, so they could not be seen or stopped there. The new window shows both; the Qt window still shows one | `test_tasks_of_both_engines_are_shown_and_steered` |
| B38 | The new core started with no chats when only the older chat files existed, and then they were never taken over | `test_the_older_chat_files_are_taken_over` |
| B39 | Asked for the battery charge, JARVIS said nothing: the panel answered only that it was closed, and told the model to keep silent | `tests/test_battery_answer.py` |
| B40 | Told to close, JARVIS said goodbye and was back two seconds later: the new window took the end of the core for a failure and started it again. The core now ends with a code of its own (4) and the window closes | `test_told_to_go_it_closes_with_the_core`, `test_an_interface_in_another_process` |
| B41 | JARVIS asked "do you want to close JARVIS?" as if about somebody else, and asked although it had been called by name. The identity text told it to call itself by its name | `test_a_goodbye_by_name_is_not_asked_about` |
| B42 | The server body read `core/prompt.txt`, but the file is called `promt.txt`. It therefore ran without the rules about judgement, voice and foreign text, and the file was missing from the list of files to send | `test_the_server_has_the_same_character` |
| B43 | Videos stuttered for the first seconds, stopped in the middle, or did not open at all | `tests/test_streamed.py` |
| B44 | Electricity board: every text stood a line too low, so numbers covered each other and the buttons were cut | Looked at in both windows |
| B45 | Presence was always "not running" | `test_presence_action` |
| B46 | News, search and prices: cut off at 5 s, empty, or a single headline, because the source was picked by chance. Yahoo first now | `tests/test_web_search.py` |
| B47 | CSV files in another encoding, a project opened in the new window, the weather's "refresh", the tariff of the electricity board: each failed or was not kept | `tests/test_answers_of_tools.py` |
| B48 | Answers such as "memory disabled" were marked as FAILED | `tests/test_answers_of_tools.py` |
| B49 | The core did not end after the posture check: the camera was held | Run again, it ends |
| B50 | Questions were in English, some showed only a key such as `confirm.run_code`, and "Run code" did not say which file | `test_questions_are_asked_in_the_language_of_the_person`, `test_code_without_a_file_is_not_asked_about` |
| B51 | "Forget all conversations" deleted nothing after the approval | `test_a_confirmed_deletion_of_all_history_happens` |
| B52 | A setting changed by voice that needs a new session cut the answer off | `test_what_a_tool_changed_is_said_before_the_reconnect` |
| B53 | The weather opened a web page and told the model nothing | `test_the_weather_is_told_and_not_searched_for` |
| B54 | A failed look at the screen blocked all later ones; a busy camera ended in an AttributeError | `test_a_camera_in_use_is_said_to_be_in_use` |
| B55 | Speaker mute and unmute failed on some worker threads (COM) | `test_the_sound_switch_works_on_any_thread` |
| B56 | Reading and clicking in the browser needed Chrome. Now the person's own browser, Yandex included, or another one that is installed | `test_a_browser_that_is_there_is_controlled` |
| B57 | Flights: "none found" when no model had read the page; the price was for a return trip | `test_unread_flights_are_not_said_to_be_missing` |
| B58 | Songs and videos could be fetched by link only, although people say a name; a link inside a playlist fetched the whole list | `test_a_song_can_be_fetched_by_its_name` |
| B59 | Boards: at 125 % a row of pixels was missing in many texts, and letters lost their bars | Looked at on three boards |
| B60 | A download said only "saved to your Music folder"; asked to send the song, the model made up a path in JARVIS's own folder | `core/recent_files.py` keeps the real paths and finds a file by its spoken name, also in another alphabet; tests, and the user's own case |
| B61 | `send_message` could not send files: it typed the path as text. Telegram, not installed, was searched for in the Start menu, which opened the browser | Files go through Unigram's own controls (`actions/_unigram.py`); a messenger that is not installed is said to be so. Run on the real app up to the Send button, which was not pressed |
| B62 | Unigram's search also offers strangers' channels with the contact's name | Only the user's own chats are taken, the open chat is compared before sending, and doubt is asked about; tests |
| B63 | The screen agent gave up when JARVIS's own window covered the program | The window goes behind and comes back; the click itself is not done; tried on a real window |
| B64 | "Play that file" was looked for among the programs | `open_app` opens documents and media, never programs; tests |
| B65 | 170 Russian texts of the interface were question marks | Translated again; none left |
| B66 | Without a key the new window was a dead end, and the core ended | The setup lives in the core (`jarvis_core/setup.py`); it waits, checks the model, keeps it and goes on without a restart; tests with the real process |
| B67 | Keys of all models but Gemini were stored in plain text | Protected like the key of Gemini, with migration and rollback; tests |
| B68 | The newest models of OpenAI, DeepSeek and Claude refused what JARVIS sent | `providers/dialects.py` learns from the refusal and asks again; tests with imitated services |
| B69 | A model that cannot use tools gave no answer at all | It talks without them, and says that it cannot act; test |
| B70 | The level of the microphone was sent when nobody could see it | Only while the window shows it; test |
| B71 | `docs/plugins.md` described plugins that are gone (discussion 104) | Rewritten from the code; a test compares the two |
| B72 | After the greeting the window no longer heard the core | The toolkit forgot the window of the assistant together with that of the greeting; the window is now named (`in_window`); test |
| B73 | Gemini could be chosen in the settings without a key, and the core failed again and again | Refused with the reason; test |
| B74 | After the setup the introduction opened in the upper right corner, behind other windows, while JARVIS read the news: it was not noticed | It comes out of the orb in the middle, above the others; the setup stays until JARVIS has started; the first words are a short hello instead of the news; test |
| B75 | The setup offered two of the three choices for the computer and did not say what each allows | All three, with a table that a test holds against `core/tool_policy`; "Allow everything" has to be ticked and ends after an hour; tests |
| B76 | What was typed while JARVIS was still connecting got no answer: the greeting or the news was sent after it, and only the last is answered | No greeting to who has written already; test |
| B77 | With a model other than Gemini on a Linux without espeak-ng, JARVIS connected again and again and never answered | Without a voice or without ears it says so and answers in writing; test, and the first start on Linux |
| B78 | Installing the released JARVIS again, or uninstalling it, deleted keys, chats and memory: they were in the folder that the installer owns | They are beside it, and are moved out by an installation or an update; tests, and tried with a real installer |
| B79 | A packaged JARVIS kept data of plugins beside the program, where every update replaced it | `core/paths.py` answers with the profile; test |
| B80 | Reminders of a packaged JARVIS never came: the program was asked to run a script and did not know how | `cli/packaged.py`; test |
| B81 | "Only check for updates" was stored as "off" | The part that was named has the last word; test |
| B82 | The packaged JARVIS had no GitHub, no Google Calendar, no recognition of faces and hands, and could not tell the language of typed text: parts named only in strings, and folders, were left out | `JARVIS.spec`; a test compares it with the repository, and a build ends when its core misses a module |
| B83 | The double clap never opened JARVIS from source on Windows: a virtual environment runs Python as two processes, and the listener took the other half of itself for an open JARVIS and kept the microphone closed | `_is_listener` in `cli/commands/clap_listener.py`; test, and tried with the real listener and a made-up microphone, twice in a row. It also listens again sooner after JARVIS has closed |
| B84 | "The updates could not be checked": GitHub answers 60 questions an hour for one address, which others may share | When it refuses, the files of the latest release are asked, which have no such limit: `core/update_service.py`, `update.rs`; tests, and tried with GitHub while the limit was spent |
| B85 | The checks on GitHub waited for computers with macOS, ran everything twice, and a release was built from nothing each time | One run for a pull request, 8 jobs instead of 16 with 2 on macOS instead of 5, every pair of system and Python by hand; dependencies of Rust and the NumPy of the installer are kept; installer and tests at the same time |
| B86 | Stopping plugins could report a worker as still running when the thread of the plugin reaped it first (Linux, macOS) | `core/plugin_isolation.py` looks again until the deadline; a test |
| B87 | Version 2.0.0 was built but not published: GitHub had no computer with macOS. Running only the failed jobs again would not have found the installer, whose name held the number of the attempt | macOS is tested on Macs with Intel, which are free sooner, is shown, and holds nothing up; the name stays the same (`release.yml`, `tests.yml`) |
| B88 | Holo Desk often did not take a panel, or dropped it on the way. Distances were measured in fractions of the picture, so in a wide one a sideways gap looked half as wide; a slowly drifting measurement counted as letting go; one camera frame drawn twice passed for two | Distances in picture widths; a hold ends when the fingers part at once; frames of the camera are counted; a fist closed from an open hand holds too; a dim picture is brightened for the models; a lesson learns the user's own pinch. Drawn hands taking, carrying and dropping a panel: pinch 36% to 75% (36 tries), fist 57% to 97% (37), fingers 2.5 cm apart taken for a pinch 2% to 7% (61). Not yet tried with real hands. `test_hands.py` |
| B89 | A closing hand seems to slip by a tenth of the screen, so the neighbour was taken or the panel jumped when let go | What an open hand was aimed at is taken; the panel stays where the fingers began to part; `test_hands.py` |
| B90 | Holo Desk was in English in every language: it called a translation function that does not exist | `i18n.t`, with Russian and Uzbek texts; `test_hands.py` |
| B91 | A setting of the type "boolean" of Network Intelligence was a text field | A switch; `settings.py` `_form` |
| B92 | The 3D model of Holo Desk was always the same sphere of lines, whatever was asked for | JARVIS builds models of simple shapes and changes them; `_shapes.py`, `test_shapes.py`. Drawn and timed with made-up models (3 to 11 ms a picture); not yet built by a real model |
| B93 | The new window lay over Holo Desk, beside the orb that is on it | It goes into that orb and comes back out of it (IPC 1.15 `stage`); tried with the real window |
| B94 | The wake word could not be switched on in any installed JARVIS: its package was not in the installer, and only a hint to "install an updated release" appeared. Where a folder of the old package was left, it counted as installed and failed later | The models run on onnxruntime, which was always included; they are fetched and checked when it is switched on; `test_wake_word.py`. Tried with synthetic voices, not yet with a real microphone |
| B95 | A failed wake word left JARVIS asleep and deaf without a word | It stays awake and says why; `test_wake_state.py` |
| B96 | Every new connection to the model put JARVIS back to sleep in the middle of a talk, and typing to it asleep was refused | Only the start puts it to sleep; typing wakes it |
| B97 | After scrolling a list of plain rows the screen agent tells the model that "the view did not move" and not to scroll there again, although it moved: too few of the coarse cells change | A column of changes taller than a few rows counts as moved; `test_screen_settle.py`, and three runs of `tools/benchmarks/screen_agent.py` |
| B98 | A list row scrolled half out of view hides the control it overlaps from the list of controls: a slider above the list was gone. Seen in a Qt window | What is in a list is cut to the part the list shows, on Windows; `test_screen_settle.py` and the same runs. macOS and Linux not looked at |
| B99 | The guard that was to tell a person's voice from the echo of JARVIS noticed none of ten phrases on loudspeakers, and it had no tests. It was used for the moment after an answer, so a quick reply could be lost | Replaced by `core/barge_in.py` (ADR-044); `test_barge_in.py` |
| B100 | A piece of sound of one sample stopped the playback and opened the speaker anew, in the middle of an answer | Such a piece is left out, and a failure of the listener stays with it; `test_barge_in.py` |
| B101 | The build guide, and the live camera in the Qt window and on the stage, asked the camera in a way it no longer knows, and failed every time | They use `Camera.read()` and the chosen camera; `test_camera_users.py` runs all three with the real `Camera` |
| B102 | After a call of a connected app was confirmed, JARVIS fell silent: it ran, but its result went only to the activity log | The result, or why nothing was done, is told to the model that asked, for every tool that asks from within another one; `tests/test_approved_results.py` |
| B103 | A message for Signal went through Instagram: "ig" is in "signal" | Short names of messengers count only as whole words; `tests/test_small_words.py` |
| B104 | "Stop everything" left research asked for in the conversation running and said that all was stopped | Both task engines are stopped; `tests/test_stop.py` |
| B105 | Moving or copying onto a file replaced it without a word, and undo did not bring it back | JARVIS asks, the old file goes to the Recycle Bin and undo returns it; the newest of several files of one name is taken from there; `tests/test_file_replacing.py` |
| B106 | Every reconnect summarised the old conversation again, one request each | Only when something was said since; `tests/test_live_session.py` |
| B107 | With a refused key, and when the server kept aborting, JARVIS reconnected in a loop without a pause | It waits until the stored key is another one, and pauses after the second abort within a minute; an error 1007 about something else no longer asks for a key |
| B108 | A single reminder of a routine vanished unsaid when JARVIS slept too long or the message did not get through | It waits until it can be heard. Work that is too late is asked about, not begun; `tests/test_routine_engine.py` |
| B109 | What was said while a tool worked, "stop everything" too, was heard only after the tool had ended | Tools run beside the receiving loop, see ADR-050 |
| B110 | A damaged memory file was written over with an empty memory | It is kept as `long_term.damaged-<time>.json` and said; a file that is only busy is not written at all; `tests/test_damaged_memory.py` |
| B111 | Undo wrote back a damaged file when it was not UTF-8 text | The bytes are kept |
| B112 | `organize_desktop` of the file tool sorted the desktop without the question the other tool asks | The same question |
| B113 | The file search stopped after 500 folders and said "not found"; "pdf" without a dot never matched | Ten seconds, near folders first and program folders last, and it says when it did not finish |
| B114 | A warning about the processor or memory was used up while JARVIS slept or spoke | It is looked at only when it can be said |
| B115 | "processes 5" set the volume to 5 | The volume words count only as whole words |
| B116 | With more than 100 reminders the oldest left the list, also those still to come | Only past ones leave it |
| B117 | In the new window the orb did not move with JARVIS's own voice but with its echo in the microphone, and not at all with headphones | His voice is sent ahead with the moment it is heard; the microphone is not shown while he speaks; `tests/test_face_reactions.py` |
| B118 | "Choose automatically" never went to the model on this computer unless the voice was Piper, though the setup chooses the voice of the system | Each provider says itself whether it is ready; also whether the files of Whisper are here; `tests/test_faults.py` |
| B119 | When hearing failed, only a technical line went to the log, and whoever spoke met silence | It is said once in plain words, by voice too; `tests/test_faults.py` |
| B120 | With hearing on this computer and an online model that could not start, the microphone was streamed to Gemini Live | JARVIS waits and says what to change; `tests/test_faults.py` |
| B121 | A local program could not be chosen as the model beside a voice or hearing from the internet | The own combination offers everything; `tests/test_settings_more.py` |
| B122 | A key typed into the model field by mistake would have been written into the log when that model failed | Only names out of JARVIS's own lists are logged, anything else as `(own)`; `tests/test_faults.py` |
| B123 | The result of a task on the screen or of a plugin cut off the sentence JARVIS was saying | It waits until that is said, 10 s at most; `tests/test_talks_on.py` |
| B124 | The window of a task on the screen was a long list in English: the model's thoughts, plans, cells and seconds | In the new window a small one: the task's name, what is done now, the step and the time, in the person's language; it closes by itself (`plugins/_screen_card.py`). The Qt window keeps the list, the seconds of each step stay in the log; `tests/test_screen_card.py` |
| B125 | Short Uzbek commands were taken for Hindi, Korean or Turkish, also with wrong numbers: nothing told the model which languages the person speaks | The likely languages are given with the transcription and in the instructions (`core/language.py`, ADR-054); `tests/test_talks_on.py` |
| B126 | Ceremonious titles in every sentence, actions told twice, and 41 s on the screen to look for music on YouTube | Plain speech, one answer for a quick action, `play_youtube` in one step (ADR-055); `tests/test_play_youtube.py` |
| B127 | Each decision on the screen took about 4 s, and longer when the model was overloaded | An open Live session decides in 0.9 s, with the old way behind it (ADR-056); `tests/test_screen_live.py` |
| B128 | "Close all windows": after the confirmation nothing closed, and JARVIS was silent or said that it was done. A browser was looked up by its long name on the taskbar, and the outcome never reached the conversation | Windows are closed as windows, the outcome is always told (ADR-057); `tests/test_asks_only_about_danger.py` |
| B129 | A video had opened, and JARVIS said the browser did not confirm it | The tab is looked for in the window titles; `tests/test_asks_only_about_danger.py` |
| B130 | "Open the Bluetooth settings" opened only the main window of the settings | 26 pages open directly on Windows; `tests/test_asks_only_about_danger.py` |
| B131 | With a model of one's own, a request made while an answer was being written was put before that answer, looked answered, and was lost | It is kept until the answer is finished; `tests/test_pipeline_order.py` |
| B132 | "Open the browser" was answered with "I could not confirm it", with the page in front of the person | A new window or title of the browser is looked for; otherwise it is said to be opening; `tests/test_asks_only_about_danger.py` |
| B133 | "Close all programs" went to the tool for one program and failed | Both tools say which is for all, and the failure names the right one; `tests/test_asks_only_about_danger.py` |
| B134 | A program that runs as administrator did not close, and JARVIS said that it asked about saving | Windows does not pass the request on; this is noticed at once and told as it is; `tests/test_asks_only_about_danger.py` |
| B135 | "Is Claude open?" was heard as "cloud" and answered about the cloud server; no tool could tell whether a program is open | `window_control` `list` with `app`: open, in the background, or not running; `tests/test_asks_only_about_danger.py` |
| B136 | With "Ask only about what is dangerous", paying, sending and deleting buttons named in Russian or Uzbek, and all such buttons in the browser, were clicked without a question | The words are known in three languages and looked for in browser clicks at both levels; `tests/test_asks_only_about_danger.py` |
| B137 | Win+R and a typed command, or text and Enter in a messenger, passed the promise to ask about code and sending | Both are asked about; `tests/test_asks_only_about_danger.py` |
| B138 | A phone's request counted as made at the computer after 25 quiet seconds, and through the cloud or the local page from the start; the screen agent never knew a phone | `core/confirm` keeps whose request it is until somebody is heard at the computer; `tests/test_approval_policy.py` |
| B139 | When replacing a file failed half way, the old one stayed in the Recycle Bin and nobody was told | It is brought back, or it is said where it is; `tests/test_file_replacing.py` |
| B140 | Changing the wake settings could wake a sleeping JARVIS | The watch waits while the detector is exchanged; `tests/test_wake_state.py` |

**Which profiles take over older data**

| Profile | Copies |
| --- | --- |
| Default: source with or without `DEBUG`, portable, installed | `config/`, `memory/`, and from the home folder old reminders, browser profiles and task history. Missing files only; originals stay |
| `JARVIS_PROFILE=shared` | The same |
| `JARVIS_PROFILE_DIR`, `JARVIS_DATA_DIR`, `JARVIS_PROFILE=<name>` | Nothing. The list of permitted files is empty: `api_keys.json` mixes settings with credentials, and every other file is private or names things outside the profile |

**Changed on purpose:** a new separate profile no longer starts with the keys and settings of the default one. A separate profile that already exists keeps what it has, including copies made by older versions.

**Known limits of a separate profile:** environment variables set by the person are used as given. The key that protects credentials on macOS and Linux belongs to the computer account, not to a profile. Window preferences kept by Qt are shared. Tools that work on the computer itself (files, scheduler, installed programs) see the real computer.

**Not fixed:** in an installed build with the default profile, `core/paths.py` still answers with the program folder, so some plugins keep data where an update may replace it. Changing that needs a migration with a way back.

No setting or data format changed. Way back: revert the commits; `.instance.lock` in the profile is an empty file and may be deleted.

## Phase 1 changes

| Area | Now | Code |
| --- | --- | --- |
| Single instance | A Windows named mutex picks the one running copy per user profile; a second launch restores it, and a maximized window stays maximized | `core/single_instance.py` |
| Gemini key | Stored through DPAPI (OS key store elsewhere). An existing plaintext key is converted at first start | `core/config_secrets.py`, `memory/config_manager.py` |
| Dashboard | Listens only after Remote Control is opened; HTTPS by default; never falls back to HTTP; both pairing routes rate limited; revoked or expired sessions lose their open connections; no elevated temp script | `dashboard/server.py` |
| Tool gate | Every model tool call is classified before it runs; unknown plugins ask first | `core/tool_policy.py`, `main.py` `_authorize_tool` |
| Computer Use | Permissions, Agent mode and application rules are read again before each screen-agent action and each automatic chat reply | `core/screenact.py`, `plugins/chat_takeover.py` |
| Approvals | Risk levels, desktop-only approval above medium, one-time binding, decision log | `core/confirm.py`, `core/approval_log.py`, `core/os_privileges.py`, `core/undo.py`, `plugins/telegram_remote.py` |
| Logs | Tool argument values are no longer printed or written to `jarvis.log` | `main.py` |

## Approval policy

`core/confirm.py` decides who may approve. The code that asks sets the risk; what is not stated counts as destructive.

| Risk | Examples | Telegram, same chat, with code | JARVIS window |
| --- | --- | --- | --- |
| Low | Volume, brightness, opening a workspace file (only when set to ask) | Yes | Yes |
| Medium | Open an app, add a calendar event, update games | Yes, with full details | Yes |
| High | Send mail or messages, run code, MCP tools, installed plugins, screen-agent steps | No | Yes |
| Destructive | Delete or overwrite files, close other windows, clear history, undo that removes a file | No | Yes |
| Privileged | Shutdown, restart, Wi-Fi, traffic capture, pairing a device | No | Yes, and the system right is checked |

- Full Access does not skip or answer any of these questions.
- An approval covers one run. It is tied to a random id, a digest of the action and its arguments, and the session that asked. A used id, changed arguments, another chat or a late answer is refused.
- A question expires after 90 seconds on either of two clocks, so changing the system time does not extend it.
- Anyone may cancel at once: the button, `/deny` in Telegram, or by asking JARVIS. Locking JARVIS cancels too.
- `approvals.jsonl` in the log folder records each decision with argument names only, never their values.

Bugs found and fixed on the way: screen-agent approvals and sending Gmail crashed, because both passed arguments the gate did not accept; their tests had replaced the gate. Correction: an earlier version of this file said a paired Telegram chat could approve questions. It could not; there was no approval route at all. `/approve` is new, and covers low and medium risk only.

## Changes users will notice

- The screen agent and chat takeover need Agent mode and their permissions. With default settings they now refuse and say what to turn on.
- New questions: chat takeover (each start), desktop organize or clean, running a file, git pull, pairing a Telegram device, disconnecting or changing connected apps, deleting conversation history or changing its retention, shutting down after game updates, calendar additions, game installs and updates, traffic capture, printer heaters, and each call of a plugin you installed yourself. Every call asks again; nothing is remembered for an hour any more.
- Undo asks first when it would delete a file or replace its contents.
- Wi-Fi on Windows needs JARVIS to run as administrator. It now says so; before, it reported success although nothing had changed.
- A thumbs-up gesture answers only low and medium risk questions.
- The mouse and keyboard tools wait while a confirmation is on screen, so JARVIS cannot press its own button.
- Phones show a certificate warning once per certificate. It is remade when the computer's address changes.
- An explicit `"dashboard_https": false` is still honoured. A missing setting now means HTTPS.

## Rollback

There is no database schema change. Before returning to an older version, restore the plaintext key, because older code cannot read the protected one. Close JARVIS, then in the project folder run:

```powershell
.venv\Scripts\python -c "from memory.config_manager import unprotect_stored_secrets as u; print(u())"
```

Or enter the key again in setup. A protected key opens only for the same Windows user on the same computer. No plaintext backup is made, because it would keep the exposure.

## Tests executed

| Check | Result |
| --- | --- |
| Phase 0 baseline, `pytest tests` | 770 passed, 1 failed (B6), 7 skipped |
| After Phase 1, `pytest tests`, isolated profile, offscreen, Windows | 846 passed, 0 failed, 7 skipped, 67 subtests passed |
| After the approval policy, same setup | 882 passed, 0 failed, 7 skipped, 67 subtests passed |
| After the reminder fix (837809b), same setup | 902 passed, 0 failed, 7 skipped |
| Approval tests against code with one protection removed (remote limit, argument check, session check) | 14, 1 and 1 failures: each removal is noticed |
| Real window, offscreen: Confirm and Cancel pressed | Confirm ran the action once, Cancel ran nothing |
| Real app started offscreen with a dummy key | Runs; no listening port; key converted; key absent from the log |
| Ruff error rules (`F,E9,PLE`) | 166 findings, 177 before; none fixed by suppression |

Not run: live voice session, a real phone, real UAC prompt, a real screen-agent task, installer, macOS and Linux, dependency CVE scan. CI results since then are in `PHASE_2_PLAN.md`.

## Known issues left open

- `core/cloud.py deploy` stops because its file list names three files that are not in the repository, and omits two that `config_manager` imports. The original branch has the same fault.
- `fix_network_access` has no caller, so JARVIS reports a Windows Firewall block but does not repair it.
- Credentials in plugin settings are still plaintext; those of the models are protected since B67.
- Outside Windows, the key that protects credentials is kept in a readable file, and without a key the credential is stored unprotected (Phase 2, step 6).
- Approval rules bind the code shipped with JARVIS. A plugin you install runs in the same process and could go around them; isolation is Phase 2 work.
- Expired reminders on a Windows that is not in English: fixed in 837809b.
- YouTube, WhatsApp and game-launcher plugins press keys without the Computer Permissions switches.

## Migration risks

| Risk | Level | Mitigation |
| --- | --- | --- |
| Qt windows inside plugins | High | Declarative panels (`core/panels.py`). Done for system, weather and battery; the other plugins still draw with Qt |
| Tightened permissions surprise users | High | Clear first-use prompts, release notes |
| Secret migration loses a key | High | Backup, verify by reading back before replacing |
| Rich chat text in Slint | High | Spike before commitment |
| Two interfaces to maintain | Medium | Freeze new Qt features |
| Packaging two runtimes with Velopack | Medium | Test in Phase 3, not Phase 7 |

## Compatibility

Memory, tasks, chats, the plugin interface and the update channel are unchanged. In settings, only the stored form of `gemini_api_key` changes; see Rollback.

## Blockers

Owner's decisions listed in `DECISIONS.md`.
