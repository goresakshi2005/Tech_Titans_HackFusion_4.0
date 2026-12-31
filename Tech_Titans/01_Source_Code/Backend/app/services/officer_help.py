"""AI help for officers (docs/DECISIONS.md #125 to #127): a draft reply, a brief on an incident, a daily briefing.
Each is advice. The AI gets facts without personal details, its answer is checked, every call leaves an audit row,
and when the AI is off or its answer fails the check a fixed text made from the same facts is used instead."""
from __future__ import annotations

import datetime as dt
import logging
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.nodes.intake import DEVANAGARI, NOT_REDACTED
from app.agents.schemas import Briefing, DraftReply, IncidentBrief
from app.config import settings
from app.db.models import AuditLog, Category, Department, Incident, IncidentLink, Insight, Ticket
from app.db.session import SessionLocal
from app.i18n.templates import DRAFT_REPLY, localized
from app.services.aggregates import is_open, is_protected, local_day
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.incidents import display_id
from app.services.llm import LLMUnavailable, call_structured, usage_field
from app.services.sla_predictor import assess_open_tickets
from app.services.why_card import LANGUAGES

log = logging.getLogger(__name__)

PROMPTS = Path(__file__).resolve().parents[1] / "agents" / "prompts"
DRAFT_MAX_CHARACTERS = 1200  # the resolution box takes 2000
BRIEF_MIN_TICKETS = 3
BRIEF_MAX_TICKETS = 12
SOON = dt.timedelta(hours=24)


@lru_cache(maxsize=4)
def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def _numbers(text: str) -> set[str]:
    """Every number in a text, with Devanagari digits read as ordinary ones."""
    return {"".join(str(unicodedata.digit(d)) for d in n) for n in re.findall(r"\d+", text)}


def _failed(db: Session, step: str, actor_id: str, exc: LLMUnavailable, **where: object) -> None:
    """No key is a normal way to run the system, so only real failures are written down."""
    if exc.code != "no_api_key":
        write_audit(db, actor_type="AI_SYSTEM", actor_id=actor_id, step=step, action=f"{step}_failed", rule_id="R7_LLM_UNAVAILABLE",
                    reason=f"The AI was not available ({exc.code}), so the fixed text was used.", **where)


# --- draft reply (#32) -------------------------------------------------------------------------------------------

def draft_reply(db: Session, ticket: Ticket, instruction: str) -> dict:
    """A resolution note for the officer to edit. Nothing is sent and the ticket is not changed."""
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    department = db.get(Department, ticket.department_id) if ticket.department_id else None
    private = ticket.identity_protected or category is None or is_protected(category)
    instruction = mask_pii(instruction)
    fallback = localized(DRAFT_REPLY, ticket.language, ticket_id=ticket.ticket_id)
    where = dict(ticket_id=ticket.ticket_id, affected_record=f"tickets/{ticket.ticket_id}")
    if private:  # the topic of a protected complaint is not sent to the AI for this
        return {"text": fallback, "ai_generated": False, "reason": "protected"}
    evidence = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket.ticket_id, AuditLog.step == "case_memory")
                         .order_by(AuditLog.audit_id.desc()).limit(1))
    summary = ((evidence.output or {}).get("evidence") or {}).get("summary") if evidence else None
    user = "\n".join([
        f"ticket number: {ticket.ticket_id}",
        f"category: {category.subcategory}",
        f"department: {department.department_name if department else 'not assigned'}",
        f"how similar past cases were resolved: {summary or 'not known'}",
        f"what the officer says was done: {instruction}",
    ])
    result = {"text": fallback, "ai_generated": False, "reason": "ai_unavailable"}
    try:
        answer = call_structured(
            _prompt("draft_reply").replace("{language}", LANGUAGES[ticket.language]), user, DraftReply, max_tokens=1024,
            name="draft_reply_agent", trace_view=lambda d: {"input": user, "output": d.model_dump()},
        )
    except LLMUnavailable as exc:
        _failed(db, "draft_reply", "draft_reply_agent", exc, **where)
        db.commit()
        return result
    text = mask_pii(answer.output.text.strip())
    allowed = _numbers(f"{ticket.ticket_id} {category.subcategory} {department.department_name if department else ''} {summary or ''} {instruction}")
    ok = bool(text) and len(text) <= DRAFT_MAX_CHARACTERS and bool(DEVANAGARI.search(text)) == (ticket.language != "en") and _numbers(text) <= allowed
    if ok:
        result = {"text": text, "ai_generated": True, "reason": None}
    else:
        result["reason"] = "check_failed"
    write_audit(
        db, actor_type="AI_SYSTEM", actor_id="draft_reply_agent", step="draft_reply", action="drafted" if ok else "draft_refused",
        model=answer.model, output={"characters": len(text), "language": ticket.language, **usage_field(answer.usage)},
        reason=("Drafted a resolution note for the officer to edit. Nothing was sent." if ok
                else "The AI draft did not pass the checks, so the fixed text was offered."), **where,
    )
    db.commit()
    return result


# --- incident brief (#26) ----------------------------------------------------------------------------------------

class NotEnough(Exception):
    """The incident has too few tickets whose text may be shown to the AI."""


def _usable(db: Session, incident: Incident) -> list[Ticket]:
    category = db.get(Category, incident.category_id)
    if is_protected(category):
        return []
    tickets = db.scalars(
        select(Ticket).join(IncidentLink, IncidentLink.ticket_id == Ticket.ticket_id)
        .where(IncidentLink.incident_id == incident.incident_id, Ticket.identity_protected.is_(False)).order_by(Ticket.created_at)
    ).all()
    return [t for t in tickets if t.description_redacted != NOT_REDACTED][-BRIEF_MAX_TICKETS:]  # the newest, if there are many


def latest_briefs(db: Session) -> dict[str, dict]:
    """The newest brief of each incident, by incident id."""
    out: dict[str, dict] = {}
    for row in db.scalars(select(Insight).where(Insight.kind == "incident_brief").order_by(Insight.id)):
        out[row.scope["incident_id"]] = {
            **row.scope["brief"], "ai_generated": row.scope["ai_generated"], "model": row.model, "created_at": row.created_at.isoformat(),
            "tickets_read": row.scope["tickets_read"],
        }
    return out


def incident_brief(db: Session, incident: Incident) -> dict:
    tickets = _usable(db, incident)
    if len(tickets) < BRIEF_MIN_TICKETS:
        raise NotEnough(f"A brief needs at least {BRIEF_MIN_TICKETS} tickets whose text is not protected.")
    category = db.get(Category, incident.category_id)
    ids = [t.ticket_id for t in tickets]
    place = ", ".join(p for p in (incident.locality, incident.taluka) if p) or "place not given"
    first, last = local_day(tickets[0].created_at), local_day(tickets[-1].created_at)
    open_count = sum(is_open(t) for t in tickets)
    fixed = {
        "likely_cause": f"Not assessed. {len(tickets)} people reported {category.subcategory.lower()} here between {first} and {last}.",
        "affected_area": place,
        "suggested_action": f"Handle the {open_count} open tickets as one job and tell every citizen when it is done." if open_count
        else "All tickets are finished. Check whether the problem came back.",
        "cited_ticket_ids": ids,
    }
    user = "\n".join([f"category: {category.subcategory}", f"place: {place}", f"reports: {len(tickets)}", ""]
                     + [f"{t.ticket_id} ({local_day(t.created_at)}): {t.description_redacted}" for t in tickets])
    brief, model, ai = fixed, None, False
    where = dict(affected_record=f"incidents/{incident.incident_id}")
    try:
        answer = call_structured(_prompt("incident_brief"), user, IncidentBrief, max_tokens=1024, name="incident_brief_agent",
                                 trace_view=lambda b: {"input": user, "output": b.model_dump()})
    except LLMUnavailable as exc:
        _failed(db, "incident_brief", "incident_brief_agent", exc, **where)
    else:
        raw = answer.output
        cited = [i for i in raw.cited_ticket_ids if i in ids]  # an id the AI made up is dropped
        texts = [mask_pii(v.strip()) for v in (raw.likely_cause, raw.affected_area, raw.suggested_action)]
        ok = all(texts) and bool(cited) and all(len(v) <= 600 for v in texts)
        if ok:
            brief = dict(zip(("likely_cause", "affected_area", "suggested_action"), texts)) | {"cited_ticket_ids": cited}
            model, ai = answer.model, True
        write_audit(
            db, actor_type="AI_SYSTEM", actor_id="incident_brief_agent", step="incident_brief", action="briefed" if ok else "brief_refused",
            model=answer.model, output={"tickets_read": len(ids), "cited": cited, **usage_field(answer.usage)},
            reason=("Suggested a likely cause for the incident from its tickets. A suggestion, not a finding." if ok
                    else "The AI brief did not pass the checks, so the fixed text was used."), **where,
        )
    db.add(Insight(
        kind="incident_brief", made_by="AI_SYSTEM" if ai else "SCHEDULER", model=model,
        scope={"incident_id": str(incident.incident_id), "brief": brief, "ai_generated": ai, "tickets_read": len(ids)},
        title=f"Brief for {display_id(incident.incident_id)}", body=brief["likely_cause"],
    ))
    db.commit()
    return latest_briefs(db)[str(incident.incident_id)]


# --- daily briefing (#37) ----------------------------------------------------------------------------------------

def briefing_facts(db: Session, now: dt.datetime) -> dict:
    """Counts only. Nothing here names a person, a place or a complaint."""
    tickets = db.scalars(select(Ticket)).all()
    assessed = assess_open_tickets(db, now)
    notes = db.scalars(select(Insight.kind).where(Insight.dismissed.is_(False), Insight.kind.in_(("surge", "repeat_failure")))).all()
    return {
        "new_last_24h": sum(t.created_at >= now - SOON for t in tickets),
        "open": sum(is_open(t) for t in tickets),
        "waiting_for_officer": sum(t.route == "human" and t.status in ("SUBMITTED", "UNDER_REVIEW", "REOPENED") for t in tickets),
        "due_within_24h": sum(not r.overdue and t.due_at is not None and t.due_at - now <= SOON for t, r in assessed),
        "overdue": sum(r.overdue for _, r in assessed),
        "surges": notes.count("surge"),
        "reported_again": notes.count("repeat_failure"),
    }


LINES = (
    ("new_last_24h", "{n} new in the last 24 hours"), ("open", "{n} open in all"), ("waiting_for_officer", "{n} waiting for an officer"),
    ("due_within_24h", "{n} due within 24 hours"), ("overdue", "{n} past the deadline"), ("surges", "{n} unusual rises to look at"),
    ("reported_again", "{n} problems reported again after closing"),
)


def _bullets(facts: dict) -> str:
    return "\n".join("- " + line.format(n=facts[key]) for key, line in LINES)


def latest_briefing(db: Session) -> dict | None:
    row = db.scalar(select(Insight).where(Insight.kind == "daily_briefing").order_by(Insight.id.desc()).limit(1))
    return row and {
        "id": row.id, "day": row.scope["day"], "text": row.body, "facts": row.scope["facts"], "ai_generated": row.scope["ai_generated"],
        "model": row.model, "created_at": row.created_at.isoformat(),
    }


def make_briefing(now: dt.datetime | None = None, *, only_if_missing: bool = False) -> dict | None:
    """Writes today's briefing. With `only_if_missing` (the scheduler) it does nothing when today already has one."""
    now = now or dt.datetime.now(dt.UTC)
    day = local_day(now).isoformat()
    with SessionLocal() as db:
        latest = latest_briefing(db)
        if only_if_missing and latest and latest["day"] == day:
            return None
        facts = briefing_facts(db, now)
        text, model, ai = _bullets(facts), None, False
        user = "\n".join(f"{key}: {value}" for key, value in facts.items())
        where = dict(affected_record=f"briefings/{day}")
        try:
            answer = call_structured(_prompt("daily_briefing"), user, Briefing, max_tokens=512, name="daily_briefing_agent",
                                     trace_view=lambda b: {"input": user, "output": b.model_dump()})
        except LLMUnavailable as exc:
            _failed(db, "daily_briefing", "daily_briefing_agent", exc, **where)
        else:
            written = answer.output.text.strip()
            # Any number the AI wrote must be one it was given: otherwise it invented a count.
            ok = bool(written) and len(written) <= 900 and _numbers(written) <= {str(v) for v in facts.values()} | {"24"}
            if ok:
                text, model, ai = written, answer.model, True
            write_audit(
                db, actor_type="AI_SYSTEM", actor_id="daily_briefing_agent", step="daily_briefing", action="briefing_written" if ok else "briefing_refused",
                model=answer.model, output={"facts": facts, **usage_field(answer.usage)},
                reason=("Turned today's counts into a paragraph for officers." if ok
                        else "The AI paragraph contained a number it was not given, so the plain list was used."), **where,
            )
        db.add(Insight(kind="daily_briefing", made_by="AI_SYSTEM" if ai else "SCHEDULER", model=model, title=f"Briefing for {day}", body=text,
                       scope={"day": day, "facts": facts, "ai_generated": ai}))
        db.commit()
        return latest_briefing(db)
