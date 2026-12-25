"""What a person agrees to at the first start, and how that is kept.

Both interfaces show these words, so that there is one agreement and not two.
"""

from __future__ import annotations

from datetime import datetime, timezone

VERSION = PRIVACY_VERSION = "1.1"

SECTIONS = (
    (
        "Use of the application",
        "JARVIS is a desktop assistant. Use it only for lawful purposes. You are responsible for the prompts, commands, files and actions you initiate.",
    ),
    (
        "Where your words go",
        "You choose the model. With a cloud model, what you say or type and what JARVIS reads for it is sent to the service you chose and processed under its own terms and privacy policy. Gemini Live also receives the sound of your voice. With a model on this computer, your words stay here. Search, plugins and connected apps use the internet in every case.",
    ),
    (
        "Local data and keys",
        "Settings, memories and logs are stored in your local JARVIS profile. The keys of the models are protected by the operating system; only where it offers no such protection they are kept as plain text. Protect your device account and do not share the profile folder.",
    ),
    (
        "Computer access",
        "Screen capture, pointer, keyboard and clipboard capabilities are optional. Keep them disabled unless needed. JARVIS must operate within the permissions you grant; review sensitive actions before confirming them.",
    ),
    (
        "Limitations and third-party terms",
        "AI output may be incorrect or incomplete. Verify important information and review actions before changing files, accounts or systems. You must follow the terms of the service you chose and applicable laws. Its use may cost money there. You can revoke a key at that service at any time.",
    ),
    (
        "Your choices and local data",
        "You can change optional computer permissions in Settings, clear saved conversations and memories using the available controls, and remove local JARVIS profile data from your device. Removing profile data may delete settings, conversations, memories and logs.",
    ),
    (
        "Notice",
        "This is a basic in-app agreement and privacy notice, not a substitute for a complete published EULA or privacy policy.",
    ),
)


def accepted(
    *,
    system: str,
    language: str,
    country: str,
    control: str,
    voice_to: str = "",
    text_to: str = "",
) -> dict:
    """The settings of a first start that was agreed to."""
    from memory import computer_control

    return {
        # Everything is allowed for an hour at most, and then it asks again.
        **computer_control.chosen(
            control if control in computer_control.CHOICES else "off",
            computer_control.MAX_MINUTES,
        ),
        "os_system": system,
        "ui_language": language,
        "country_code": country,
        "terms_accepted": True,
        "cloud_voice_consent": bool(voice_to),
        "cloud_text_consent": text_to or voice_to,
        "agreement_version": VERSION,
        "privacy_notice_version": PRIVACY_VERSION,
        "terms_accepted_at": datetime.now(timezone.utc).isoformat(),
        "onboarding_completed": True,
    }
