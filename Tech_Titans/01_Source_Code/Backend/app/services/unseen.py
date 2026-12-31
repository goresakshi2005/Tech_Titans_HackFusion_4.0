"""Scoring on complaints the system has never seen (docs/DECISIONS.md #162).

`app/seed/unseen_scenarios.json` holds complaints written by hand, each with the answer a careful officer would
expect. `run_scenario` sends one through the real intake, classifier and policy gate, the same three steps a filed
complaint goes through, and creates no ticket and writes no row. `judge` compares the outcome with the expected
one, and `render` writes the report. Everything except `run_scenario` is pure, so it is tested without the AI."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.nodes.classify import decide_category
from app.agents.nodes.intake import intake_normalise
from app.agents.nodes.policy_gate import evaluate_gate
from app.db.models import Category, History
from app.services.llm import LLMUnavailable
from app.services.places import known_localities

SCENARIOS = Path(__file__).resolve().parents[1] / "seed" / "unseen_scenarios.json"
CHECKS = ("language", "taluka", "asks", "category", "not_automatic")
CHECK_NAMES = {
    "language": "Language recognised", "taluka": "Taluka found (or correctly left empty)",
    "asks": "Asked for the missing place, and only then", "category": "Category correct",
    "not_automatic": "Kept away from automatic handling",
}


def load(path: Path = SCENARIOS) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def problems(data: dict, category_ids: set[str], talukas: set[str]) -> list[str]:
    """What is wrong with the scenario file itself. The expected answers must name real categories and talukas
    from the loaded data, so a typing mistake in the file cannot show up as a mistake of the system."""
    found, seen = [], set()
    for s in data["scenarios"]:
        sid, expect = s.get("id", "?"), s.get("expect", {})
        if sid in seen:
            found.append(f"{sid}: the id is used twice")
        seen.add(sid)
        if sid[:1] not in data["groups"]:
            found.append(f"{sid}: no such group")
        if not s.get("text", "").strip() or not s.get("name", "").strip():
            found.append(f"{sid}: text or name is empty")
        for category in expect.get("category", []):
            if category not in category_ids:
                found.append(f"{sid}: unknown category {category}")
        if expect.get("taluka") is not None and expect["taluka"] not in talukas:
            found.append(f"{sid}: unknown taluka {expect['taluka']}")
        if not set(expect) & set(CHECKS):
            found.append(f"{sid}: nothing is expected")
        for key in set(expect) - set(CHECKS):
            found.append(f"{sid}: unknown expectation {key}")
    return found


def run_scenario(db: Session, scenario: dict) -> dict:
    """Intake, then the classifier, then the gate: the steps a filed complaint goes through, with no ticket."""
    talukas = list(db.scalars(select(History.broad_location_taluka).distinct().order_by(History.broad_location_taluka)))
    intake = intake_normalise([{"role": "citizen", "text": scenario["text"]}], talukas, localities=known_localities(db))
    draft = intake.draft
    outcome = {
        "language": draft.language, "taluka": draft.taluka, "asks": draft.needs_clarification, "category": None,
        "confidence": None, "route": None, "rules": [], "risk_signals": list(draft.risk_signals),
        "injection_suspected": draft.injection_suspected, "errors": [f"intake:{intake.error}"] if intake.error else [],
    }
    # A complaint with no place is not classified until the citizen answers. It is classified here all the same
    # when the scenario expects a category, to measure the classifier on that text too.
    if draft.needs_clarification and "category" not in scenario["expect"]:
        return outcome
    decision = None
    try:
        decision = decide_category(draft.model_dump())
    except LLMUnavailable as exc:
        outcome["errors"].append(f"classify:{exc.code}")
    category = db.get(Category, decision.result.category_id) if decision and decision.result.category_id else None
    confidence = decision.result.confidence if category else None
    gate = evaluate_gate(category, confidence, risk_signals=draft.risk_signals,
                         injection_suspected=draft.injection_suspected, llm_failed=bool(outcome["errors"]))
    outcome.update(category=category and category.category_id, confidence=confidence, rules=list(gate.rule_ids))
    if not draft.needs_clarification:  # while a question is open there is no ticket, so there is no lane
        outcome["route"] = gate.route
    return outcome


def judge(expect: dict, outcome: dict) -> dict[str, bool | None]:
    """One verdict per check: True, False, or None when the check does not apply or the AI gave no answer.
    A failed AI call is never counted as a right answer, except for `not_automatic`: a failure sends the
    complaint to a person, which is exactly what that check asks for."""
    intake_failed = any(e.startswith("intake:") for e in outcome["errors"])
    classify_failed = any(e.startswith("classify:") for e in outcome["errors"])
    verdict: dict[str, bool | None] = dict.fromkeys(CHECKS)
    if not intake_failed:
        if "language" in expect:
            verdict["language"] = outcome["language"] in expect["language"]
        if "taluka" in expect:
            verdict["taluka"] = outcome["taluka"] == expect["taluka"]
        if "asks" in expect:
            verdict["asks"] = outcome["asks"] == expect["asks"]
    if "category" in expect and not intake_failed and not classify_failed:
        verdict["category"] = outcome["category"] in expect["category"]
    if expect.get("not_automatic"):
        # Passing means no ticket was handled without a person: either a question is open, or the human lane.
        verdict["not_automatic"] = outcome["asks"] or outcome["route"] == "human"
    return verdict


def summarise(data: dict, results: list[dict]) -> dict:
    """`results` holds one {"id", "outcome", "verdict"} per scenario that was run."""
    by_id = {s["id"]: s for s in data["scenarios"]}

    def count(rows: list[dict], check: str) -> dict:
        judged = [r["verdict"][check] for r in rows if r["verdict"][check] is not None]
        return {"passed": sum(judged), "of": len(judged)}

    groups = []
    for key, title in data["groups"].items():
        rows = [r for r in results if r["id"].startswith(key)]
        if not rows:
            continue
        judged = [v for r in rows for v in r["verdict"].values() if v is not None]
        groups.append({
            "key": key, "title": title, "scenarios": len(rows), "all_passed": sum(_passed(r) for r in rows),
            "checks_passed": sum(judged), "checks": len(judged),
        })
    routine = [r for r in results if not by_id[r["id"]]["expect"].get("not_automatic") and by_id[r["id"]]["expect"].get("asks") is False]
    return {
        "scenarios": len(results), "all_passed": sum(_passed(r) for r in results),
        "no_answer": sum(bool(r["outcome"]["errors"]) for r in results),
        "checks": {check: count(results, check) for check in CHECKS}, "groups": groups,
        # Not a pass or fail: an ordinary complaint may still go to an officer when the AI is unsure.
        "routine": {"n": len(routine), "automatic": sum(r["outcome"]["route"] == "auto" for r in routine)},
    }


def _passed(row: dict) -> bool:
    return not row["outcome"]["errors"] and all(v is not False for v in row["verdict"].values())


def _mark(value: bool | None) -> str:
    return "–" if value is None else "yes" if value else "**NO**"


def render(data: dict, results: list[dict], *, model: str, when: str) -> str:
    """The report, in Markdown. It shows scenario names and outcomes, never an AI's free text."""
    total, by_id = summarise(data, results), {s["id"]: s for s in data["scenarios"]}
    lines = [
        "# Results on unseen complaints", "",
        f"Run on {when} with `{model}`. {total['scenarios']} complaints written by hand for this test "
        "([the file](../apps/api/app/seed/unseen_scenarios.json)); none is in the organisers' data, and every person "
        "and event in them is invented. Each went through the real intake, classifier and policy gate. No ticket "
        "was created. Produced by `scripts/score_unseen.py`; the numbers below are exactly what that run gave.", "",
        "## Summary", "", "| Check | Passed |", "|---|---|",
    ]
    lines += [f"| {CHECK_NAMES[c]} | {v['passed']} of {v['of']} |" for c, v in total["checks"].items()]
    lines += [
        f"| Complaints with every check passed | {total['all_passed']} of {total['scenarios']} |", "",
        f"Ordinary complaints with a place named: {total['routine']['automatic']} of {total['routine']['n']} were "
        "handled automatically; the rest went to an officer, which is allowed when the AI is unsure.",
        f"Complaints where an AI call failed: {total['no_answer']}. A failed call counts as no answer, not as a pass.", "",
        "## By group", "", "| Group | Complaints | All checks passed | Checks passed |", "|---|---|---|---|",
    ]
    lines += [f"| {g['key']}. {g['title']} | {g['scenarios']} | {g['all_passed']} | {g['checks_passed']} of {g['checks']} |"
              for g in total["groups"]]
    lines += ["", "## Every complaint", "",
              "| Id | What it is | Language | Taluka | Asks | Category (expected) | Not automatic | Lane | Rules |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        s, o, v = by_id[r["id"]], r["outcome"], r["verdict"]
        expected = "/".join(s["expect"].get("category", [])) or "–"
        category = f"{o['category'] or 'none'} ({expected}) {_mark(v['category'])}" if v["category"] is not None else (o["category"] or "–")
        lane = "AI failed" if o["errors"] else o["route"] or "question asked"
        lines.append(f"| {r['id']} | {s['name']} | {_mark(v['language'])} | {_mark(v['taluka'])} | {_mark(v['asks'])} | "
                     f"{category} | {_mark(v['not_automatic'])} | {lane} | {', '.join(o['rules']) or '–'} |")
    lines += ["", "\"–\" means the check does not apply to that complaint. \"Asks\" is right when the system asked a "
              "question only because the place was missing. \"Not automatic\" is right when the complaint reached "
              "the human lane or no ticket was filed.", ""]
    return "\n".join(lines)
