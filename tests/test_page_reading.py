"""From HTML to search terms, on a small page written for this test.

The accuracy check in CI starts from saved search terms, so it cannot see a fault in
reading a page. These tests cover that part.
"""

from evals.evaluate import terms_in
from src import agent

FILLER = "<p>" + "word " * 1_000 + "</p>"
PAGE = f"""<html><head><title>Acme docs</title><style>.graphql {{}}</style></head><body>
<script>var hidden = "webhook";</script>
<h1>REST APIs</h1><p>Every endpoint needs a <b>Bearer</b> value or two <code>x-api-key</code> headers.</p>
<ul><li>OAuth2 apps</li><li>Use the CLI for clients.</li></ul>
{FILLER}<p>Free trials: start your free trial.</p>{FILLER * 5}<p>Contact sales about our MCP server.</p></body></html>"""


def read(monkeypatch, html=PAGE):
    monkeypatch.setattr(agent, "fetch_raw", lambda url: html)
    return agent.fetch_page("https://acme.example/docs")


def test_terms_found_on_a_page(monkeypatch):
    # "graphql" and "webhook" are only in a style and a script. "contact sales" and "mcp" come after the limit.
    assert terms_in(read(monkeypatch).text) == [
        "bearer", "cli", "endpoint", "free trial", "oauth2", "rest api", "x-api-key",
    ]


def test_short_terms_match_whole_words_only():
    assert terms_in("client climb pathway") == []
    assert terms_in("the cli, a pat") == ["cli", "pat"]


def test_only_the_first_25000_characters_are_read(monkeypatch):
    page = read(monkeypatch)
    assert page.title == "Acme docs"
    assert len(page.text) == 25_000


def test_a_page_without_text_is_not_ok(monkeypatch):
    assert read(monkeypatch, "<html><script>app()</script></html>").ok is False
