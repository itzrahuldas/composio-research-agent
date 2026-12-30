"""The scoring itself: a wrong scorer would make every result wrong."""

import json
from collections import Counter

import pytest

from evals import evaluate
from src.agent import LlmReply
from src.labels import FIELDS, LIST_FIELDS, label_text

GOLD = evaluate.gold_labels()


def perfect_answers():
    answers = {app: {field: [] if field in LIST_FIELDS else "unknown" for field in FIELDS} for app in evaluate.scored_apps()}
    for (app, field), label in GOLD.items():
        answers[app][field] = label.split("; ") if field in LIST_FIELDS else label
    return answers


def test_perfect_answers_score_100_percent():
    assert evaluate.scores(perfect_answers())["all"] == (77, 77)
    assert evaluate.mistakes(perfect_answers()) == []


def test_one_wrong_value_costs_one_point():
    answers = perfect_answers()
    answers["GitHub"]["surface"] = ["http"]
    assert evaluate.scores(answers)["surface"] == (14, 15)
    assert evaluate.scores(answers)["all"] == (76, 77)
    assert evaluate.mistakes(answers) == [("GitHub", "surface", "graphql; http", "http")]


def test_an_app_without_an_answer_counts_as_wrong():
    answers = perfect_answers()
    del answers["Slack"]
    assert evaluate.scores(answers)["all"] == (72, 77)


def test_order_repeats_and_unscored_labels_do_not_matter():
    assert label_text("auth_methods", ["oauth2", "other", "key_or_token", "oauth2"]) == "key_or_token; oauth2"
    assert label_text("auth_methods", ["other"]) == "none_found"
    assert label_text("surface", []) == "none_found"


def test_most_common_answer_scores_the_size_of_the_largest_group():
    scores = evaluate.scores(evaluate.most_common_answers())
    for field in FIELDS:
        labels = Counter(label for (_, name), label in GOLD.items() if name == field)
        assert scores[field] == (max(labels.values()), sum(labels.values()))


PRICE = {"input": 1.0, "cached_input": 0.1, "cache_write": 1.25, "output": 5.0}


def reply(**tokens):
    counts = {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, **tokens}
    return LlmReply(answer=perfect_answers()["Slack"], model="m", seconds=1.0, **counts)


def test_cost_uses_the_right_price_for_each_kind_of_token():
    cost = evaluate.cost_usd(
        PRICE, reply(input_tokens=1_000_000, cached_tokens=200_000, cache_write_tokens=400_000, output_tokens=100_000)
    )
    assert cost == pytest.approx(0.4 * 1.0 + 0.2 * 0.1 + 0.4 * 1.25 + 0.1 * 5.0)


@pytest.fixture
def offline_run(monkeypatch, tmp_path):
    """run_llm without page texts, key, network or the repo's results folder."""
    monkeypatch.setattr(evaluate.agent, "make_client", lambda **_: None)
    prices = tmp_path / "prices.json"
    prices.write_text(json.dumps({"models": {"m": PRICE}}))
    pages_of = evaluate.pages_of
    monkeypatch.setattr(evaluate, "PRICES", prices)
    monkeypatch.setattr(evaluate, "RESULTS", tmp_path)
    monkeypatch.setattr(evaluate, "pages_of", lambda app, with_text: pages_of(app, False))
    return tmp_path


def test_spending_limit_stops_before_the_call(offline_run, monkeypatch):
    calls = []

    def ask(*_args):
        calls.append(1)
        return reply(output_tokens=evaluate.MAX_OUTPUT_TOKENS)

    monkeypatch.setattr(evaluate.agent, "ask_llm", ask)
    with pytest.raises(evaluate.EvalError, match="stopped before"):
        evaluate.run_llm("m", 0.10)
    assert calls and len(calls) * evaluate.MAX_OUTPUT_TOKENS * PRICE["output"] / 1_000_000 <= 0.10
    run = json.loads((offline_run / "m.json").read_text(encoding="utf-8"))
    assert len(run["answers"]) == len(calls)  # answers that were paid for are kept


@pytest.mark.parametrize("limit", [float("nan"), float("inf"), 0.0, -1.0])
def test_a_limit_must_be_a_real_amount(offline_run, limit):
    with pytest.raises(evaluate.EvalError, match="max-usd"):
        evaluate.run_llm("m", limit)


def test_a_second_run_asks_only_for_what_is_missing(offline_run, monkeypatch):
    asked = []

    def ask(seed, *_args):
        asked.append(seed.app)
        if len(asked) == 4:
            raise evaluate.agent.LlmError("the request failed (RateLimitError)")
        return reply(output_tokens=10)

    monkeypatch.setattr(evaluate.agent, "ask_llm", ask)
    with pytest.raises(evaluate.EvalError, match="same command again"):
        evaluate.run_llm("m", 5.0)
    assert len(asked) == 4  # a wrong key or a network fault stops the run at once
    evaluate.run_llm("m", 5.0)
    assert asked == evaluate.scored_apps()[:4] + evaluate.scored_apps()[3:]
    run = json.loads((offline_run / "m.json").read_text(encoding="utf-8"))
    assert len(run["answers"]) == len(evaluate.scored_apps())
    assert run["errors"] == {}


def test_money_spent_earlier_counts_towards_the_limit(offline_run, monkeypatch):
    monkeypatch.setattr(evaluate.agent, "ask_llm", lambda *_: reply(output_tokens=evaluate.MAX_OUTPUT_TOKENS))
    for _ in range(3):
        with pytest.raises(evaluate.EvalError, match="stopped before"):
            evaluate.run_llm("m", 0.10)
    run = json.loads((offline_run / "m.json").read_text(encoding="utf-8"))
    assert sum(call["usd"] for call in run["calls"].values()) <= 0.10


def test_paid_answers_for_other_pages_are_not_overwritten(offline_run):
    saved = {"name": "m", "pages_fetched_at": "earlier", "answers": {"Slack": {}}, "calls": {}, "errors": {}}
    (offline_run / "m.json").write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(evaluate.EvalError, match="other pages"):
        evaluate.run_llm("m", 5.0)
    assert json.loads((offline_run / "m.json").read_text(encoding="utf-8")) == saved


def test_an_app_without_page_text_stops_the_run_before_it_costs_money(offline_run, monkeypatch):
    monkeypatch.setattr(evaluate, "pages_of", lambda app, with_text: [])
    monkeypatch.setattr(evaluate.agent, "ask_llm", lambda *_: pytest.fail("no call may be made"))
    with pytest.raises(evaluate.EvalError, match="no page text"):
        evaluate.run_llm("m", 5.0)


def test_llm_command_without_a_key_says_what_is_missing(monkeypatch, capsys):
    monkeypatch.setattr(evaluate.agent, "load_env_file", lambda: None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr("sys.argv", ["evaluate", "llm", "--model", "gpt-6-luna", "--max-usd", "1"])
    assert evaluate.main() == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().err


def test_refused_answers_are_saved_and_counted_as_wrong(offline_run, monkeypatch):
    def ask(seed, *_args):
        if seed.app == "Slack":
            raise evaluate.agent.LlmError("the model refused", reply(output_tokens=5))
        return reply(output_tokens=10)

    monkeypatch.setattr(evaluate.agent, "ask_llm", ask)
    evaluate.run_llm("m", 5.0)
    run = json.loads((offline_run / "m.json").read_text(encoding="utf-8"))
    assert run["errors"] == {"Slack": "the model refused"}
    assert "Slack" not in run["answers"]


def test_cost_of_an_unusable_answer_is_reported(offline_run, monkeypatch):
    def ask(*_args):
        raise evaluate.agent.LlmError("wrong shape", reply(output_tokens=1_000))

    monkeypatch.setattr(evaluate.agent, "ask_llm", ask)
    evaluate.run_llm("m", 5.0)
    run = json.loads((offline_run / "m.json").read_text(encoding="utf-8"))
    assert run["answers"] == {}
    assert sum(call["usd"] for call in run["calls"].values()) == pytest.approx(18 * 0.005)


def test_unknown_price_is_refused(offline_run):
    with pytest.raises(evaluate.EvalError, match="price"):
        evaluate.run_llm("model-without-price", 5.0)


def test_page_list_holds_no_page_text():
    for page in evaluate.read_json(evaluate.PAGES)["pages"]:
        assert set(page) == {"app", "url", "title", "status", "characters", "sha256", "terms_found"}
        assert set(page["terms_found"]) <= set(evaluate.vocabulary())


def test_keyword_run_from_terms_equals_the_run_from_full_text():
    if not evaluate.PAGE_TEXTS.exists():
        pytest.skip("the page texts are only on the computer that ran the fetch command")
    assert evaluate.keyword_answers(with_text=True) == evaluate.keyword_answers()


def test_check_passes_on_the_saved_results(capsys):
    evaluate.check()
    assert "at or above every floor" in capsys.readouterr().out


def test_check_fails_when_the_keyword_version_gets_worse(monkeypatch):
    monkeypatch.setitem(evaluate.agent.AUTH_TERMS, "OAuth2", ["authorization code"])
    monkeypatch.setattr(evaluate, "vocabulary", lambda: evaluate.read_json(evaluate.PAGES)["vocabulary"])
    with pytest.raises(evaluate.EvalError, match="Keyword version, auth_methods: .* the floor is"):
        evaluate.check()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"pages_fetched_at": "2020-01-01T00:00:00+00:00"}, "read other pages"),
        ({"answers": {}}, "is not complete"),
    ],
)
def test_report_and_check_refuse_runs_that_cannot_be_compared(monkeypatch, tmp_path, change, message):
    run = evaluate.read_json(evaluate.RESULTS / "keyword.json")
    (tmp_path / "keyword.json").write_text(json.dumps(run), encoding="utf-8")
    (tmp_path / "m.json").write_text(json.dumps({**run, "name": "m", **change}), encoding="utf-8")
    monkeypatch.setattr(evaluate, "RESULTS", tmp_path)
    for command in (evaluate.check, evaluate.report):
        with pytest.raises(evaluate.EvalError, match=message):
            command()


def test_a_lower_floor_needs_a_clear_yes(monkeypatch, tmp_path, capsys):
    floors = tmp_path / "floors.json"
    higher = {"Keyword version": {**evaluate.read_json(evaluate.FLOORS)["Keyword version"], "verdict": 17}}
    floors.write_text(json.dumps(higher), encoding="utf-8")
    monkeypatch.setattr(evaluate, "FLOORS", floors)
    with pytest.raises(evaluate.EvalError, match="verdict: 17 -> "):
        evaluate.accept(allow_lower=False)
    assert evaluate.read_json(floors) == higher
    evaluate.accept(allow_lower=True)
    assert evaluate.read_json(floors) != higher


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_report_keeps_the_line_endings_of_the_readme(monkeypatch, tmp_path, newline):
    copy = tmp_path / "README.md"
    text = evaluate.README.read_text(encoding="utf-8").replace("\n", newline)
    copy.write_bytes(text.encode("utf-8"))
    monkeypatch.setattr(evaluate, "README", copy)
    evaluate.write_report()
    assert copy.read_bytes() == text.encode("utf-8")


def test_a_failed_fetch_changes_nothing(monkeypatch, tmp_path):
    pages, texts = tmp_path / "pages.json", tmp_path / "pages"
    texts.mkdir()
    pages.write_bytes(evaluate.PAGES.read_bytes())
    monkeypatch.setattr(evaluate, "PAGES", pages)
    monkeypatch.setattr(evaluate, "PAGE_TEXTS", texts)
    monkeypatch.setattr(evaluate.agent, "fetch_page", lambda url: evaluate.PageHit(url, "", None, False, "", "offline"))
    with pytest.raises(evaluate.EvalError, match="nothing was saved"):
        evaluate.fetch(None)
    assert pages.read_bytes() == evaluate.PAGES.read_bytes()
    assert not list(texts.iterdir())


def test_check_fails_when_a_search_term_is_added(monkeypatch):
    monkeypatch.setitem(evaluate.agent.MCP_TERMS, "MCP", ["mcp", "a new term"])
    with pytest.raises(evaluate.EvalError, match="keyword lists changed"):
        evaluate.check()


def test_check_fails_when_a_saved_answer_or_the_readme_is_edited(monkeypatch, tmp_path):
    edited = tmp_path / "README.md"
    text = evaluate.README.read_text(encoding="utf-8")
    edited.write_text(text.replace("| Keyword version |", "| Keyword version (great) |"), encoding="utf-8")
    monkeypatch.setattr(evaluate, "README", edited)
    with pytest.raises(evaluate.EvalError, match="README table"):
        evaluate.check()
