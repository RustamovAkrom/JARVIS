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


def test_a_source_that_answers_nothing_does_not_end_the_search(monkeypatch):
    asked = []

    class Sources:
        def __init__(self, timeout=None):
            assert timeout  # one that never answers must not hold the talk

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def text(self, query, *, max_results, backend):
            asked.append(backend)
            if backend == "yahoo":
                raise RuntimeError("timed out")
            return [{"title": "T", "body": "S", "href": "https://t.example/"}]

    monkeypatch.setattr(w, "_get_ddgs", lambda: Sources)
    assert w._ddg_search("kettle")[0]["url"] == "https://t.example/"
    assert asked == ["yahoo", "auto"]


def test_a_comparison_that_found_nothing_says_so(monkeypatch):
    monkeypatch.setattr(w, "_gemini_search", lambda q: 1 / 0)
    monkeypatch.setattr(w, "_ddg_search", lambda q, max_results: [])
    assert w._compare(["A", "B"], "price") == "No results found for: A, B"


def test_one_headline_is_not_enough(monkeypatch):
    """The source that answered first had a single one now and then."""
    from actions import web_search

    asked = []

    class Fake:
        def __init__(self, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def news(self, query, max_results=8, backend="auto"):
            asked.append(backend)
            if backend == "auto":
                raise RuntimeError("No results found.")
            count = {"yahoo": 1, "bing": 5}[backend]
            return [{"title": f"{backend} {n}"} for n in range(count)]

    monkeypatch.setattr(web_search, "_get_ddgs", lambda: Fake)
    rows = web_search._ddg_news("news", max_results=6)
    assert [row["title"] for row in rows] == [f"bing {n}" for n in range(5)]
    assert asked == ["yahoo", "bing"]
