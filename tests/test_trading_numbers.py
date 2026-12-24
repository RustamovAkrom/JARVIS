"""The change of a price is against the day before, not against a month ago."""

import pytest

from plugins import trading_agent


def _answer(monkeypatch, meta, closes):
    asked = []

    class Reply:
        def json(self):
            return {
                "chart": {
                    "result": [
                        {
                            "meta": meta,
                            "timestamp": list(range(len(closes))),
                            "indicators": {"quote": [{"close": closes}]},
                        }
                    ]
                }
            }

    monkeypatch.setattr(
        trading_agent, "_http_get", lambda url, *a, **k: (asked.append(url), Reply())[1]
    )
    return asked


@pytest.mark.parametrize("percent", [10.0, None])
def test_previous_close_is_yesterday(monkeypatch, percent):
    meta = {"regularMarketPrice": 110.0, "chartPreviousClose": 50.0}
    if percent is not None:
        meta["regularMarketChangePercent"] = percent
    _answer(monkeypatch, meta, [60.0, 100.0, 110.0])
    quote = trading_agent._quote_summary("AAPL")
    assert quote["previous_close"] == pytest.approx(100)
    assert quote["change"] == pytest.approx(10)
    assert quote["change_pct"] == pytest.approx(10)


def test_a_50_day_average_is_not_made_of_one_month(monkeypatch):
    asked = _answer(monkeypatch, {}, [float(i) for i in range(1, 121)])
    result = trading_agent._technical_summary("AAPL")
    assert "range=6mo" in asked[0]
    assert result["sma_50"] == pytest.approx(sum(range(71, 121)) / 50)
    _answer(monkeypatch, {}, [1.0] * 30)
    assert trading_agent._technical_summary("AAPL")["bias"] == "Insufficient data"
