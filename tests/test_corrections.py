"""The corrected matrix, its log of corrections and the case-study page must agree."""

import csv
import hashlib
import json
import re
from datetime import date

import pytest

from src import research_agent
from src.agent import ROOT


def read(path):
    with (ROOT / path).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle, delimiter="|"))


MATRIX = {row["app"]: row for row in read("data/apps_research.csv")}
CORRECTIONS = read("data/corrections.csv")
JULY_MATRIX_SHA256 = "4c84172641ee8adf43926a16a8b34de797b3ab537a6767f042e11bcc39b9f0ff"
JULY = {(row["app"], row["field"]): row["july_value"] for row in CORRECTIONS}


def test_every_correction_is_in_the_matrix():
    assert len(JULY) == len(CORRECTIONS)
    for row in CORRECTIONS:
        assert MATRIX[row["app"]][row["field"]] == row["new_value"] != row["july_value"], row


def test_every_correction_has_a_date_and_a_source():
    assert all(date(2026, 7, 31) < date.fromisoformat(row["checked_on"]) for row in CORRECTIONS)
    assert all(row["source"].startswith("https://") for row in CORRECTIONS)


def test_gold_set_shows_the_july_values():
    for row in read("evals/gold_set.csv"):
        key = (row["app"], row["field"])
        assert row["matrix_value"] == JULY.get(key, MATRIX[row["app"]][row["field"]]), key


def test_every_value_that_changed_its_label_was_corrected():
    contradicted = {(row["app"], row["field"]) for row in read("evals/gold_set.csv") if row["status"] == "contradicted"}
    assert contradicted <= set(JULY)


def test_corrections_do_not_change_the_pages_that_are_scored():
    scored = {row["app"] for row in read("evals/gold_set.csv") if row["status"] == "scored"}
    pages = json.loads((ROOT / "evals/pages.json").read_text(encoding="utf-8"))["pages"]
    for app in scored:
        assert research_agent.split_evidence(MATRIX[app]) == [page["url"] for page in pages if page["app"] == app]


@pytest.mark.parametrize("app", MATRIX)
def test_mcp_text_says_clearly_whether_there_is_an_official_server(app):
    text = MATRIX[app]["mcp"]
    assert research_agent.is_official_mcp(MATRIX[app]) == text.startswith("Official")
    assert text.startswith("Official") or "no official" in text.lower()


def test_undoing_the_log_gives_the_july_matrix():
    """Any change to the matrix that is not in the log changes this hash."""
    july = research_agent.july_matrix(list(MATRIX.values()), CORRECTIONS)
    text = "\n".join("|".join(row.values()) for row in july)
    assert hashlib.sha256(text.encode()).hexdigest() == JULY_MATRIX_SHA256
    assert sum(research_agent.is_official_mcp(row) for row in july) == 19
    assert sum(research_agent.verdict_bucket(row) == "Ready today" for row in july) == 66


def test_page_and_queue_are_built_from_the_current_data(tmp_path, monkeypatch):
    monkeypatch.setattr(research_agent, "ROOT", tmp_path)
    for name in ("HTML_PATH", "QUEUE_PATH"):
        monkeypatch.setattr(research_agent, name, tmp_path / getattr(research_agent, name).name)
    assert research_agent.main(["--build"]) == 0

    def without_date(path):
        return re.sub(r"Last generated \d{4}-\d\d-\d\d", "", path.read_text(encoding="utf-8"))

    assert without_date(ROOT / "index.html") == without_date(tmp_path / "index.html")
    assert without_date(ROOT / "data/toolkit_queue.json") == without_date(tmp_path / "toolkit_queue.json")


def test_readme_numbers_match_the_matrix():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    apps = list(MATRIX.values())
    buckets = [research_agent.verdict_bucket(row) for row in apps]
    assert f"- {buckets.count('Ready today')} apps are ready to build today" in readme
    assert f"- {buckets.count('Ready after gate')} more are buildable" in readme
    assert f"- {sum(map(research_agent.is_official_mcp, apps))} apps have an official MCP server" in readme
    assert f"{len(CORRECTIONS)} corrections in {len({row['app'] for row in CORRECTIONS})} apps" in readme
