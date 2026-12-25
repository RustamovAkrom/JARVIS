"""How found pages are written down for the person and the model."""

from actions import web_search as w


def test_news_are_a_list_with_links():
    found = [
        {
            "title": "Rust 2.0 *is* out",
            "snippet": "word " * 100,
            "url": "https://www.example.org/a_(b)",
            "source": "Example",
        },
        {"title": "", "snippet": "without a title"},
    ]
    text = w._format_news("rust", found)
    first, words, link = text.split("\n")
    assert first == "1. **Rust 2.0 \\*is\\* out** · Example"
    assert words.endswith("word…") and len(words) < 230
    assert link == "   [example.org](https://www.example.org/a_%28b%29)"
    assert w._format_news("rust", []) == "No news found for: rust"


def test_a_page_cannot_bring_formatting_or_a_strange_link():
    text = w._format_ddg(
        "x",
        [
            {
                "title": "![a](http://spy/pixel.png)\n# Heading",
                "snippet": "<img src=x> `run`",
                "url": "javascript:alert(1)",
            }
        ],
    )
    assert "\n#" not in text and "![a]" not in text and "\\<img" in text
    assert "](" not in text.replace("\\](", ""), "no link to anything but a page"


def test_a_comparison_has_a_heading_for_each(monkeypatch):
    monkeypatch.setattr(w, "_gemini_search", lambda q: 1 / 0)
    row = {"title": "T", "snippet": "S", "url": "https://t.example/"}
    monkeypatch.setattr(w, "_ddg_search", lambda q, max_results: [row])
    text = w._compare(["A", "B"], "price")
    assert text.startswith("## A\n\n1. **T**") and "\n\n## B\n\n1. " in text
