"""What each shipped plugin is called in the settings, in words for people.

The description inside a plugin is written for the model. Every text here has
to be in locales/ui (tests/test_shelf.py). A plugin that the person has added
is shown with its own `label` and `summary`.
"""

from __future__ import annotations

from dataclasses import dataclass

CONNECTOR, SKILL, PLUGIN, ADD = "connector", "skill", "plugin", "add"

_GOOGLE = (
    "Google asks everybody who uses such a program for a free key of their own. It takes about ten minutes, once.",
    "Open console.cloud.google.com and create a project with any name.",
    "Under “APIs & Services → Library” find the Google app you want here and press Enable.",
    "Under “OAuth consent screen” choose External, fill in a name and your e-mail, and add your own address as a test user.",
    "Under “Credentials” choose “Create credentials → OAuth client ID → Desktop app”. Copy the client ID and the client secret into the fields below.",
    "Press the button to sign in, tick every box on the page of Google and allow it.",
)


@dataclass(frozen=True)
class About:
    label: str
    about: str
    icon: str
    say: str = ""  # an example of what to say
    shelf: str = PLUGIN
    steps: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()  # without these settings it cannot work


# The page where the first key is given out.
PAGES = {
    "gmail_control": "https://console.cloud.google.com/apis/library/gmail.googleapis.com",
    "calendar_control": "https://console.cloud.google.com/apis/library/calendar-json.googleapis.com",
    "telegram_remote": "https://t.me/BotFather",
    "home_assistant": "https://iot.tuya.com",
}

SHELF: dict[str, About] = {
    # ── apps and accounts ────────────────────────────────────────────────────
    "gmail_control": About(
        "Gmail",
        "Reads, finds and writes your mail. Before sending it asks you.",
        "mail",
        "Do I have new mail?",
        CONNECTOR,
        _GOOGLE,
        ("token",),
    ),
    "calendar_control": About(
        "Google Calendar",
        "Shows your events and adds new ones.",
        "calendar",
        "What is on my calendar tomorrow?",
        CONNECTOR,
        _GOOGLE,
        ("token",),
    ),
    "telegram_remote": About(
        "JARVIS in Telegram",
        "Your own bot: write to JARVIS from the phone and get answers, files and screenshots.",
        "send",
        "Start the Telegram bridge",
        CONNECTOR,
        (
            "In Telegram write to @BotFather, send /newbot and follow him. He gives you a token: put it below.",
            "Think up a secret phrase, put it below as the pairing code and switch the bridge on.",
            "Send this phrase to your new bot once. Then this phone is approved.",
        ),
        ("bot_token",),
    ),
    "whatsapp_call": About(
        "WhatsApp calls",
        "Calls a contact by voice or video.",
        "phone",
        "Call Mom on WhatsApp",
        CONNECTOR,
        ("WhatsApp has to be installed on this computer and signed in.",),
    ),
    "whatsapp_guard": About(
        "Incoming WhatsApp calls",
        "Says who is calling, and answers or declines as you say.",
        "phone-incoming",
        "Watch my WhatsApp calls",
        CONNECTOR,
        (
            "WhatsApp has to be installed on this computer and signed in.",
            "WhatsApp does not allow programs to operate it and may restrict your account. Use this rarely and only for your own calls.",
        ),
    ),
    "obsidian_vault": About(
        "Obsidian",
        "Finds, reads and writes your notes.",
        "notebook-pen",
        "Add to today's note: call the bank",
        CONNECTOR,
        ("Name the folder of your notes below, or press the button to find it.",),
        ("vault_path",),
    ),
    "home_assistant": About(
        "Smart light",
        "Switches a Tuya or Smart Life light and sets its colour and brightness.",
        "lightbulb",
        "Make the light blue",
        CONNECTOR,
        (
            "The light has to work in the Smart Life app on your phone.",
            "On iot.tuya.com create a free account and a Cloud project for the region of your phone app.",
            "There open “Devices → Link App Account” and scan the code with Smart Life.",
            "Copy the Access ID, the Access Secret and the Device ID into the fields below.",
        ),
        ("api_key", "device_id"),
    ),
    "printer_control": About(
        "3D printer",
        "Shows the progress of a Bambu or Creality printer, pauses it and sets the heat.",
        "printer",
        "How long will the print take?",
        CONNECTOR,
        ("The printer and this computer have to be in the same network.",),
        ("ip",),
    ),
    "cloud_agent": About(
        "JARVIS on your server",
        "Long work goes on there while this computer is off.",
        "cloud",
        "Do this in the cloud and tell me tomorrow",
        CONNECTOR,
        (
            "You need a server of your own on which JARVIS runs. Put the pairing code it shows into the field below.",
        ),
        ("pair_code",),
    ),
    # ── abilities ────────────────────────────────────────────────────────────
    "screen_agent": About(
        "Work on the screen",
        "Does a task in any program with the mouse and the keyboard while you watch.",
        "mouse-pointer-click",
        "Open YouTube and play some quiet music",
    ),
    "live_panels": About(
        "Panels: computer, weather, battery",
        "Shows the load of the computer, the weather in any city and the battery.",
        "gauge",
        "Show me the weather in Tashkent",
    ),
    "planet_watch": About(
        "Planet",
        "A globe and a map with earthquakes, storms, planes and the space station.",
        "globe",
        "Show me the planet",
    ),
    "disk_map": About(
        "Disk map",
        "Shows what takes up space on the disk. It deletes nothing.",
        "hard-drive",
        "What takes up space on my computer?",
    ),
    "holo_desk": About(
        "Holo Desk",
        "The camera picture with glass panels that you move with your hands.",
        "hand",
        "Open the holo desk",
    ),
    "gesture_control": About(
        "Gestures",
        "An open palm stops JARVIS, a swipe changes the track, a pinch sets the volume.",
        "hand",
        "Turn on gesture control",
    ),
    "media_downloader": About(
        "Download video and music",
        "Saves a video, or only its sound, from YouTube, Instagram, TikTok and other sites.",
        "download",
        "Download this video",
    ),
    "video_summarizer": About(
        "Video in short",
        "Tells what a video or a recording is about and answers questions about it.",
        "video",
        "Summarize this video",
    ),
    "youtube_controller": About(
        "YouTube control",
        "Pauses, rewinds and skips in the open YouTube tab.",
        "play",
        "Pause the video",
    ),
    "excel_writer": About(
        "Excel tables",
        "Makes a real Excel file with totals and charts from your words.",
        "table",
        "Make a table of my expenses for the week",
    ),
    "document_review": About(
        "Read a contract",
        "Shows what a document asks of you and what to look at before you sign.",
        "file-text",
        "Check this contract",
    ),
    "code_helper": About(
        "Code helper",
        "Writes, explains and runs code.",
        "code",
        "Write a script that renames my photos by date",
    ),
    "github_sentinel": About(
        "Git",
        "The state of your local Git projects and public pages of GitHub. To work with your account, connect GitHub under Apps.",
        "git-branch",
        "What is the Git status of my project?",
    ),
    "build_guide": About(
        "Build guide",
        "Looks at parts through the camera and shows how to connect them.",
        "wrench",
        "How do I connect these?",
    ),
    "quiz": About(
        "Quiz",
        "Puts questions about any topic on the screen and counts the right answers.",
        "circle-question-mark",
        "Quiz me on capitals",
    ),
    "spaced_repetition": About(
        "Flashcards",
        "Cards that come back just before you would forget them.",
        "layers",
        "Make flashcards about Spanish verbs",
    ),
    "pomodoro": About(
        "Focus timer",
        "Work and breaks in turn, and how long you have worked today.",
        "timer",
        "Start a focus session",
    ),
    "event_countdown": About(
        "Birthdays and dates",
        "Remembers dates and says how many days are left.",
        "cake",
        "When is Mom's birthday?",
    ),
    "shopping_list": About(
        "Shopping list",
        "Keeps your list and ticks off what you have bought.",
        "shopping-cart",
        "Add milk to the shopping list",
    ),
    "shop_assistant": About(
        "Prices in shops",
        "Compares real prices, stock and delivery in online shops.",
        "tag",
        "Find the cheapest PS5 controller",
    ),
    "flight_finder": About(
        "Flights",
        "Finds flights for your trip and names the best ones.",
        "plane",
        "Find a cheap flight to Istanbul on Friday",
    ),
    "notification_reader": About(
        "Notifications",
        "Reads out the notifications of Windows and waits for the one you need.",
        "bell",
        "What notifications do I have?",
    ),
    "chat_takeover": About(
        "Answer in a chat for me",
        "Reads the chat open on the screen and answers in your manner until you stop it.",
        "messages-square",
        "Take over this conversation",
    ),
    "auto_pause_eyes": About(
        "Pause when I leave",
        "Pauses the video when you leave the desk and goes on when you are back.",
        "eye",
        "Turn on auto pause",
    ),
    "face_activation": About(
        "Lock JARVIS",
        "Asks for a PIN, a password or your face before JARVIS opens.",
        "lock",
        "Lock JARVIS",
    ),
    "network_radar": About(
        "Devices in the network",
        "Shows who is in your Wi-Fi, measures the speed and warns of new devices.",
        "radar",
        "Who is on my Wi-Fi?",
    ),
    "network_intelligence": About(
        "Network traffic",
        "Examines recorded traffic. Needs Wireshark and is meant for specialists.",
        "network",
        "Analyse this PCAP file",
    ),
    "pc_electricity_cost": About(
        "Cost of electricity",
        "Estimates how much power the computer uses and what it costs.",
        "zap",
        "How much electricity does this computer use?",
    ),
    "game_updater": About(
        "Games: Steam and Epic",
        "Installs and updates games and shows the progress.",
        "gamepad-2",
        "Update my games",
    ),
    "trading_agent": About(
        "Stocks",
        "Prices, news and charts of shares. This is not advice on what to buy.",
        "chart-line",
        "Show me the chart of Apple",
    ),
    "connected_apps": About(
        "Tools of the connected apps",
        "Lets JARVIS use the apps you have connected. Without it they stay idle.",
        "plug",
    ),
}
