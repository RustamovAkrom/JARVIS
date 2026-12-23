"""On GitHub, name each failed test on the run's summary page."""

import os

_SHOWN = 10  # GitHub keeps no more than this from one step


def pytest_terminal_summary(terminalreporter):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    stats = terminalreporter.stats
    failed = stats.get("failed", []) + stats.get("error", [])
    for report in failed[:_SHOWN]:
        text = f"{report.nodeid}\n{str(report.longrepr)[-1500:]}"
        for raw, escaped in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
            text = text.replace(raw, escaped)
        terminalreporter.write_line(f"::error title=Failed test::{text}")
