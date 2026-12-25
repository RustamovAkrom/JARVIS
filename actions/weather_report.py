"""The weather in words, from the same source as the weather board.

It used to open a web search and say "Showing the weather": the model then knew
nothing about the weather it had been asked for.
"""

from __future__ import annotations

import webbrowser
from urllib.parse import quote_plus

from core import weather_met

_asked = ""  # the city last asked about: "and tomorrow?"


def remember_asked(city: str) -> None:
    global _asked
    _asked = str(city or "").strip()


def last_city() -> str:
    return _asked


def _degrees(value) -> str:
    return "?" if value is None else f"{float(value):z.0f}"


def facts_for(city: str, when: str = "") -> str:
    """Now and the coming days, for the model to answer from."""
    found = weather_met.forecast_days(city)
    now = found["now"]
    lines = [
        f"{found['place']}. Now {_degrees(now['temp_c'])}°C, {now['symbol']}, "
        f"feels like {_degrees(now['feels_c'])}°C, "
        f"wind {_degrees(now['wind_kmh'])} km/h."
    ]
    for day in found["daily"][:7]:
        if day["min_c"] is None or day["max_c"] is None:
            continue
        rain = f"{day['rain_mm'] or 0:.0f} mm"
        if day["rain_pct"] is not None:
            rain = f"{day['rain_pct']:.0f}%, {rain}"
        lines.append(
            f"{day['date']}: {_degrees(day['min_c'])} to {_degrees(day['max_c'])}°C, "
            f"{day['symbol']}, rain {rain}."
        )
    asked = f" The user asked about: {when}." if when else ""
    return " ".join(lines) + asked + " Say briefly only what was asked about."


def weather_action(parameters: dict, player=None, session_memory=None) -> str:
    args = parameters or {}
    city = str(args.get("city") or "").strip() or _asked
    if not city:
        return "status=ask question=which city the user wants the weather for"
    try:
        facts = facts_for(city, str(args.get("time") or "").strip())
    except Exception as exc:
        reason = str(exc) or type(exc).__name__
        print(f"[Weather] {reason}")
        # The person can still read it for themselves.
        url = f"https://www.google.com/search?q={quote_plus(f'weather in {city}')}"
        opened = webbrowser.open(url)
        return (
            f"status=failed reason=the weather could not be fetched ({reason})"
            + (" a web search for it is open in the browser" if opened else "")
            + "; do not guess the weather"
        )
    remember_asked(city)
    return facts


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "weather_report",
    "description": (
        "The weather now and for the next days in a city, as facts to answer "
        "from in words."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "city": {"type": "STRING", "description": "City name"},
            "time": {
                "type": "STRING",
                "description": "What it was asked for: today, tomorrow, a date",
            },
        },
        "required": ["city"],
    },
    "handler": weather_action,
}
