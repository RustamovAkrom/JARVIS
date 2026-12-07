"""Country/region choices shared by onboarding and Settings."""

from PyQt6.QtCore import QLocale


def country_options() -> list[tuple[str, str]]:
    """Return ISO-like territory codes and localized English territory names."""
    options: dict[str, str] = {}
    try:
        territories = QLocale.territories()
    except AttributeError:
        territories = []
    for territory in territories:
        try:
            name = str(QLocale.territoryToString(territory)).strip()
            locale_name = QLocale(QLocale.Language.English, territory).name()
            if "_" not in locale_name:
                continue
            code = locale_name.rsplit("_", 1)[-1].upper()
        except (TypeError, ValueError, RuntimeError):
            continue
        if name and len(code) == 2 and code.isalpha():
            options[code] = name
    if not options:
        options = {
            "AU": "Australia",
            "BR": "Brazil",
            "CA": "Canada",
            "CN": "China",
            "FR": "France",
            "DE": "Germany",
            "IN": "India",
            "ID": "Indonesia",
            "IT": "Italy",
            "JP": "Japan",
            "KZ": "Kazakhstan",
            "KR": "South Korea",
            "MY": "Malaysia",
            "NL": "Netherlands",
            "PK": "Pakistan",
            "RU": "Russia",
            "SA": "Saudi Arabia",
            "SG": "Singapore",
            "ZA": "South Africa",
            "ES": "Spain",
            "TR": "Türkiye",
            "AE": "United Arab Emirates",
            "GB": "United Kingdom",
            "US": "United States",
            "UZ": "Uzbekistan",
        }
    return sorted(options.items(), key=lambda item: item[1].casefold())


def detect_country_code() -> str:
    """Use the operating-system locale as a suggestion, never as a hard fact."""
    try:
        locale_name = QLocale.system().name()
        if "_" not in locale_name:
            return ""
        code = locale_name.rsplit("_", 1)[-1].upper()
    except Exception:
        return ""
    return code if len(code) == 2 and code.isalpha() else ""
