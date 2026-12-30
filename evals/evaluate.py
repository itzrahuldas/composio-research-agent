"""Compare the keyword version and language models on the same verified values.

    python -m evals.evaluate fetch                             download the evidence pages (free)
    python -m evals.evaluate keyword                           run the keyword version (free, offline)
    python -m evals.evaluate llm --model NAME --max-usd 0.50   run one model (paid)
    python -m evals.evaluate report                            put the results in the README (free, offline)
    python -m evals.evaluate accept                            make today's scores the new floors (free, offline)
    python -m evals.evaluate check                             what CI runs (free, offline)

The scoring rules are in the README. The page texts belong to the vendors, so they
stay on your computer in evals/pages/. The repo stores their address, size, hash and
the search terms that the keyword version found in them, which is enough to repeat the
keyword run without the pages. "check" therefore does not test how a page is read; that is
in tests/test_page_reading.py.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import statistics
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src import agent
from src.agent import AppSeed, PageHit
from src.labels import FIELDS, LIST_FIELDS, keyword_labels, label_text

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GOLD = HERE / "gold_set.csv"
PAGES = HERE / "pages.json"
PAGE_TEXTS = HERE / "pages"
PRICES = HERE / "prices.json"
RESULTS = HERE / "results"
FLOORS = HERE / "floors.json"
README = ROOT / "README.md"
MARKS = ("<!-- results:start -->", "<!-- results:end -->")

MAX_OUTPUT_TOKENS = 8_000


class EvalError(RuntimeError):
    """A problem to show without a traceback."""


# ---------- files ----------


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle, delimiter="|"))


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, indent=1, ensure_ascii=False) + "\n")


def gold_labels() -> dict[tuple[str, str], str]:
    """(app, field) -> expected label, for the values that are scored."""
    return {(row["app"], row["field"]): row["label"] for row in read_csv(GOLD) if row["status"] == "scored"}


def scored_apps() -> list[str]:
    return list(dict.fromkeys(app for app, _ in gold_labels()))


def seeds_by_app() -> dict[str, AppSeed]:
    return {seed.app: seed for seed in agent.read_seeds()}


# ---------- pages ----------


def vocabulary() -> list[str]:
    """Every term that the keyword version searches for."""
    groups = (agent.AUTH_TERMS, agent.ACCESS_TERMS, agent.SURFACE_TERMS, agent.MCP_TERMS)
    return sorted({term for group in groups for terms in group.values() for term in terms})


def terms_in(text: str) -> list[str]:
    lower = text.lower()
    return [term for term in vocabulary() if agent.term_in_text(lower, term)]


def text_path(url: str) -> Path:
    return PAGE_TEXTS / f"{hashlib.sha256(url.encode()).hexdigest()[:16]}.txt"


def fetch(user_agent: str | None, allow_missing: bool = False) -> None:
    """Download the evidence pages of the verified apps, as the agent itself reads them.

    Nothing is saved if a page that had text before now has none, for example without
    a connection: the page texts exist only on this computer.
    """
    agent.USER_AGENT = user_agent or agent.USER_AGENT
    matrix = {row["app"]: row for row in read_csv(agent.ROOT / "data" / "apps_research.csv")}
    apps = list(dict.fromkeys(row["app"] for row in read_csv(GOLD)))
    jobs = [(app, url.strip()) for app in apps for url in matrix[app]["evidence"].split(";") if url.strip()]
    with ThreadPoolExecutor(6) as pool:
        hits = list(pool.map(lambda job: agent.fetch_page(job[1]), jobs))
    had_text = {page["url"] for page in read_json(PAGES)["pages"] if page["characters"]} if PAGES.exists() else set()
    lost = [url for (_, url), hit in zip(jobs, hits) if url in had_text and not hit.text]
    if lost and not allow_missing:
        raise EvalError("nothing was saved, because these pages had text before and now have none "
                        "(--allow-missing saves anyway):\n" + "\n".join(lost))

    PAGE_TEXTS.mkdir(exist_ok=True)
    pages = []
    for (app, url), hit in zip(jobs, hits):
        text_path(url).write_bytes(hit.text.encode("utf-8"))
        pages.append(
            {
                "app": app,
                "url": url,
                "title": hit.title,
                "status": hit.status,
                "characters": len(hit.text),
                "sha256": hashlib.sha256(hit.text.encode("utf-8")).hexdigest(),
                "terms_found": terms_in(hit.text),
            }
        )
        print(f"{hit.status} {len(hit.text):>6} characters  {app}: {url}")
    write_json(PAGES, {"fetched_at": now(), "vocabulary": vocabulary(), "pages": pages})


def pages_of(app: str, with_text: bool) -> list[PageHit]:
    """The saved pages of one app: the full text, or only the search terms found in it."""
    hits = []
    for page in read_json(PAGES)["pages"]:
        if page["app"] != app:
            continue
        text = " | ".join(page["terms_found"]) or "-" if page["characters"] else ""
        if with_text:
            path = text_path(page["url"])
            if not path.exists():
                raise EvalError("the page texts are not on this computer; run the fetch command first")
            text = path.read_bytes().decode("utf-8")
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != page["sha256"]:
                raise EvalError(f"{page['url']} is not the version listed in pages.json")
        hits.append(PageHit(page["url"], page["title"], page["status"], bool(text), text))
    return hits


# ---------- runs ----------


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def keyword_answers(with_text: bool = False) -> dict[str, dict[str, Any]]:
    if read_json(PAGES)["vocabulary"] != vocabulary():
        raise EvalError("the keyword lists changed; run fetch, keyword and report again")
    seeds = seeds_by_app()
    answers = {}
    for app in scored_apps():
        row = agent.extract_heuristic(seeds[app], pages_of(app, with_text), "evaluation")
        answers[app] = keyword_labels(row.evidence_terms, row.access, row.mcp, row.verdict)
    return answers


def run_keyword() -> None:
    run = {"name": "Keyword version", "pages_fetched_at": read_json(PAGES)["fetched_at"], "answers": keyword_answers()}
    write_json(RESULTS / "keyword.json", run)


def cost_usd(price: dict[str, float], reply: agent.LlmReply) -> float:
    plain = reply.input_tokens - reply.cached_tokens - reply.cache_write_tokens
    return (
        plain * price["input"]
        + reply.cached_tokens * price["cached_input"]
        + reply.cache_write_tokens * price["cache_write"]
        + reply.output_tokens * price["output"]
    ) / 1_000_000


def load_run(model: str) -> dict[str, Any]:
    """The saved run of a model, to be continued, or an empty one."""
    path, fetched_at = RESULTS / f"{model}.json", read_json(PAGES)["fetched_at"]
    if not path.exists():
        return {"name": model, "pages_fetched_at": fetched_at, "answers": {}, "calls": {}, "errors": {}}
    run = read_json(path)
    if run["pages_fetched_at"] != fetched_at:
        raise EvalError(f"{path.name} holds paid answers for other pages; move it away to start again")
    return run


def worst_case_usd(price: dict[str, float], characters: int) -> float:
    """Upper limit for the next call: one token per 2 characters and the longest answer allowed."""
    dearest_input = max(price["input"], price["cache_write"])
    return (characters / 2 * dearest_input + MAX_OUTPUT_TOKENS * price["output"]) / 1_000_000


def run_llm(model: str, max_usd: float, client: Any = None) -> None:
    """Ask one model about every scored app that it has not answered yet.

    An answer that is refused, cut off or in the wrong shape is a result: it is saved and
    counts as wrong. A request that gets no answer is not a result: the run stops, and the
    same command continues it later. The limit covers everything saved for this model.
    """
    if not (math.isfinite(max_usd) and max_usd > 0):
        raise EvalError("--max-usd must be an amount above 0")
    prices = read_json(PRICES)["models"]
    if model not in prices:
        raise EvalError(f"add the price of {model} to {PRICES.name} first")
    price, path, run, seeds = prices[model], RESULTS / f"{model}.json", load_run(model), seeds_by_app()
    pages = {app: pages_of(app, with_text=True) for app in scored_apps()}
    unreadable = [app for app, hits in pages.items() if not any(hit.ok for hit in hits)]
    if unreadable:
        raise EvalError(f"no page text for {', '.join(unreadable)}")

    # No automatic retries: a repeated request could be billed without being counted.
    client = client or agent.make_client(max_retries=0)
    spent = sum(call["usd"] for call in run["calls"].values())
    for app in scored_apps():
        if app in run["answers"] or app in run["errors"]:
            continue
        size = sum(len(message["content"]) for message in agent.build_messages(seeds[app], pages[app]))
        if spent + worst_case_usd(price, size) > max_usd:
            raise EvalError(f"stopped before {app}: ${spent:.4f} spent and the next call could pass ${max_usd}")
        try:
            reply = agent.ask_llm(seeds[app], pages[app], model, client, MAX_OUTPUT_TOKENS)
            run["answers"][app] = reply.answer
        except agent.LlmError as exc:
            if exc.reply is None:
                raise EvalError(f"{app}: {exc}. Run the same command again to continue.") from exc
            reply = exc.reply
            run["errors"][app] = str(exc)
        cost = cost_usd(price, reply)
        spent += cost
        run["calls"][app] = {
            "at": now(),
            "seconds": reply.seconds,
            "input_tokens": reply.input_tokens,
            "cached_tokens": reply.cached_tokens,
            "cache_write_tokens": reply.cache_write_tokens,
            "output_tokens": reply.output_tokens,
            "usd": round(cost, 6),
        }
        write_json(path, run)
        print(f"{app}: {run['errors'].get(app, 'answered')}, {reply.seconds} s, ${cost:.5f}")


# ---------- scoring ----------


def most_common_answers() -> dict[str, dict[str, Any]]:
    """The simplest rival: always give the label that is most frequent in the gold set."""
    top: dict[str, Any] = {}
    for field in FIELDS:
        labels = Counter(label for (_, name), label in gold_labels().items() if name == field)
        label = min(labels, key=lambda item: (-labels[item], item))
        top[field] = label.split("; ") if field in LIST_FIELDS else label
    return {app: top for app in scored_apps()}


def mistakes(answers: dict[str, dict[str, Any]]) -> list[tuple[str, str, str, str]]:
    """(app, field, expected, given) for every scored value that is wrong or missing."""
    wrong = []
    for (app, field), expected in gold_labels().items():
        given = label_text(field, answers[app][field]) if app in answers else "no_answer"
        if given != expected:
            wrong.append((app, field, expected, given))
    return wrong


def scores(answers: dict[str, dict[str, Any]]) -> dict[str, tuple[int, int]]:
    """field -> (right, scored), plus the total under "all"."""
    scored = Counter(field for _, field in gold_labels())
    wrong = Counter(field for _, field, _, _ in mistakes(answers))
    result = {field: (scored[field] - wrong[field], scored[field]) for field in FIELDS}
    result["all"] = (sum(scored.values()) - sum(wrong.values()), sum(scored.values()))
    return result


def saved_runs() -> list[dict[str, Any]]:
    """All saved runs, keyword version first. They must be complete and have read the same pages."""
    runs = [read_json(path) for path in sorted(RESULTS.glob("*.json"))]
    for run in runs:
        if run["pages_fetched_at"] != read_json(PAGES)["fetched_at"]:
            raise EvalError(f"{run['name']} read other pages than the ones in {PAGES.name}; run it again")
        if set(scored_apps()) - set(run["answers"]) - set(run.get("errors", {})):
            raise EvalError(f"the run of {run['name']} is not complete; run it again")
    return sorted(runs, key=lambda run: run["name"] != "Keyword version")


def report() -> str:
    """The results as Markdown. The README holds this text, and CI compares the two."""
    baseline = {"name": "Always the most common answer", "answers": most_common_answers()}
    lines = [
        "| Version | " + " | ".join(f"`{field}`" for field in FIELDS) + " | All values | Cost | Median time per app |",
        "|---|" + "---:|" * (len(FIELDS) + 3),
    ]
    for run in [baseline, *saved_runs()]:
        table = scores(run["answers"])
        cells = [f"{right}/{total}" for right, total in (table[field] for field in FIELDS)]
        right, total = table["all"]
        cells.append(f"**{right}/{total} ({right / total:.0%})**")
        calls = list(run.get("calls", {}).values())
        cells.append(f"${sum(call['usd'] for call in calls):.4f}" if calls else "free")
        times = [call["seconds"] for call in calls]
        cells.append(f"{statistics.median(times):.1f} s" if times else "no model call")
        lines.append(f"| {run['name']} | " + " | ".join(cells) + " |")

    lines += ["", "Most common errors, with the number of apps:", ""]
    for run in saved_runs():
        kinds = Counter((field, expected, given) for _, field, expected, given in mistakes(run["answers"]))
        top = sorted(kinds.items(), key=lambda item: (-item[1], item[0]))[:4]
        text = "; ".join(f"`{f}` says `{given}`, not `{expected}` ({n})" for (f, expected, given), n in top)
        lines.append(f"- {run['name']}: {text or 'none'}.")
    return "\n".join(lines)


def readme_parts() -> tuple[str, str, str]:
    """The README before, inside and after the results marks."""
    before, start, rest = README.read_bytes().decode("utf-8").partition(MARKS[0])
    inside, end, after = rest.partition(MARKS[1])
    if not start or not end:
        raise EvalError("the README has no results section")
    return before, inside, after


def write_report() -> None:
    before, _, after = readme_parts()
    newline = "\r\n" if "\r\n" in before else "\n"
    table = f"\n\n{report()}\n\n".replace("\n", newline)
    README.write_bytes(f"{before}{MARKS[0]}{table}{MARKS[1]}{after}".encode("utf-8"))
    print(report())


def accept(allow_lower: bool) -> None:
    old = read_json(FLOORS) if FLOORS.exists() else {}
    new = {run["name"]: {f: right for f, (right, _) in scores(run["answers"]).items()} for run in saved_runs()}
    lower = [
        f"{name}, {field}: {floor} -> {new.get(name, {}).get(field, 'no result')}"
        for name, floors in old.items()
        for field, floor in floors.items()
        if new.get(name, {}).get(field, -1) < floor
    ]
    if lower and not allow_lower:
        raise EvalError("these floors would go down; use --allow-lower if that is right:\n" + "\n".join(lower))
    write_json(FLOORS, new)
    print("\n".join(["Saved the floors.", *lower]))


def check() -> None:
    """Fail if accuracy dropped, or if saved results or README no longer match the code."""
    problems = []
    if keyword_answers() != read_json(RESULTS / "keyword.json")["answers"]:
        problems.append("the keyword version now gives other answers than results/keyword.json")
    current = {"Keyword version": keyword_answers()}
    current |= {run["name"]: run["answers"] for run in saved_runs() if run["name"] != "Keyword version"}
    floors = read_json(FLOORS)
    for name, answers in current.items():
        for field, (right, total) in scores(answers).items():
            floor = floors.get(name, {}).get(field)
            if floor is None:
                problems.append(f"floors.json has no value for {name}, {field}")
            elif right < floor:
                problems.append(f"{name}, {field}: {right}/{total} right, the floor is {floor}")
    if readme_parts()[1].replace("\r\n", "\n").strip() != report():
        problems.append("the README table is not the output of the report command")
    if problems:
        raise EvalError("\n".join(problems))
    print(f"Accuracy is at or above every floor for: {', '.join(current)}. The README table is up to date.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    download = commands.add_parser("fetch")
    download.add_argument("--user-agent")
    download.add_argument("--allow-missing", action="store_true")
    commands.add_parser("keyword")
    llm = commands.add_parser("llm")
    llm.add_argument("--model", default=None, help="default: OPENAI_MODEL")
    llm.add_argument("--max-usd", type=float, required=True)
    commands.add_parser("report")
    commands.add_parser("accept").add_argument("--allow-lower", action="store_true")
    commands.add_parser("check")
    args = parser.parse_args()
    agent.load_env_file()
    try:
        if args.command == "fetch":
            fetch(args.user_agent, args.allow_missing)
        elif args.command == "keyword":
            run_keyword()
        elif args.command == "llm":
            if not os.getenv("OPENAI_API_KEY"):
                raise EvalError("the llm command needs OPENAI_API_KEY, in the environment or in .env")
            run_llm(args.model or agent.model_name(), args.max_usd)
        elif args.command == "report":
            write_report()
        elif args.command == "accept":
            accept(args.allow_lower)
        else:
            check()
    except EvalError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
