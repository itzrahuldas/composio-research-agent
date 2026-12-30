"""The gold set must stay in step with the research files it is built from."""

import csv
from collections import Counter

import pytest

from src.agent import ROOT
from src.labels import CHOICES, FIELDS, LIST_FIELDS
from src.research_agent import verdict_bucket

VERDICT_LABELS = {
    "Ready today": "ready",
    "Ready after gate": "ready_with_gate",
    "Outreach needed": "outreach",
    "No public build path": "not_buildable",
}


def read(path):
    with (ROOT / path).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle, delimiter="|"))


GOLD = read("evals/gold_set.csv")
MATRIX = {row["app"]: row for row in read("data/apps_research.csv")}
MANUAL = read("data/manual_verification.csv")
SCORED = [row for row in GOLD if row["status"] == "scored"]


def test_every_checked_value_is_listed_once():
    expected = [(row["app"], field) for row in MANUAL for field in FIELDS]
    assert [(row["app"], row["field"]) for row in GOLD] == expected
    assert len(GOLD) == 135


def test_counts_in_the_readme():
    assert Counter(row["status"] for row in GOLD) == {
        "scored": 77,
        "pending": 40,
        "contradicted": 13,
        "unreadable": 4,
        "no_single_label": 1,
    }


def test_matrix_text_is_unchanged():
    changed = [row["app"] for row in GOLD if row["matrix_value"] != MATRIX[row["app"]][row["field"]]]
    assert not changed


def test_apps_with_unsupported_values_are_left_out_completely():
    unclear = {row["app"] for row in MANUAL if row["final_supported"] != row["fields_checked"]}
    assert {row["app"] for row in GOLD if row["status"] == "pending"} == unclear


@pytest.mark.parametrize("row", SCORED, ids=lambda row: f"{row['app']}-{row['field']}")
def test_label_is_allowed(row):
    labels = row["label"].split("; ")
    assert set(labels) <= set(CHOICES[row["field"]])
    assert labels == sorted(labels)
    assert len(labels) == 1 or row["field"] in LIST_FIELDS


def test_labels_follow_the_matrix_text():
    for row in SCORED:
        text = row["matrix_value"].lower()
        if row["field"] == "verdict":
            assert row["label"] == VERDICT_LABELS[verdict_bucket(MATRIX[row["app"]])], row
        elif row["field"] == "mcp":
            assert row["label"] == ("none" if text.startswith("no official") else "official"), row
        elif row["field"] == "access":
            assert (row["label"] == "self_serve") == ("self-serve" in text and "not generally" not in text), row
        elif row["field"] == "surface":
            assert ("graphql" in row["label"]) == ("graphql" in text), row


def test_every_value_left_out_has_a_reason():
    assert all(row["note"] for row in GOLD if row["status"] != "scored")
    assert all(row["link"].startswith("https://") for row in GOLD if row["status"] == "contradicted")
