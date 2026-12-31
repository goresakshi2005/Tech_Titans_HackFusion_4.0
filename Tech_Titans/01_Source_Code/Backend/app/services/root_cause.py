"""Extension 6: recurring hotspots and possible root causes (docs/DECISIONS.md #184).

Two things look alike in a count and are not: many people reporting one event, and the same problem coming back
after it was repaired. This module tells them apart. Complaints of one kind in one locality are put in order of
time and cut into episodes: reports belong to one episode while the problem is open; a report filed after the
recorded repair starts a new episode. One episode with many reports is one incident. Several episodes, each after
a repair, is a problem that returns, and only that suggests a cause the repairs did not reach.

Rules in code, no AI model. What comes out is a suggestion for an officer: the case IDs, dates and places it rests
on, what is uncertain about it, and a proposed preventive inspection. Nothing is changed on any complaint.
Protected categories and protected complaints are never grouped."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, Department, History, Ticket
from app.services.aggregates import is_protected
from app.services.incidents import display_id
from app.services.places import same_locality

COORDINATION_CATEGORY = "C029"  # spec 3.1; a case about a hotspot is not itself a symptom
REPAIRED = ("Resolved", "Closed")  # history.status values that carry a repair date
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


@dataclass
class Case:
    case_id: str
    source: str  # ticket | history
    category_id: str
    taluka: str | None
    locality: str
    filed: dt.date
    repaired: dt.date | None
    incident: str | None = None


@dataclass
class Episode:
    cases: list[Case] = field(default_factory=list)

    @property
    def started(self) -> dt.date:
        return self.cases[0].filed

    @property
    def last_report(self) -> dt.date:
        return self.cases[-1].filed

    @property
    def repaired(self) -> dt.date | None:
        """When the episode ended: the last repair, once every report in it has one."""
        dates = [c.repaired for c in self.cases]
        return max(dates) if all(dates) else None


@dataclass
class Group:
    category_id: str
    taluka: str | None
    locality: str
    cases: list[Case] = field(default_factory=list)


def _cases(db: Session, today: dt.date) -> list[Case]:
    since = today - dt.timedelta(days=settings.ROOT_CAUSE_LOOKBACK_DAYS)
    allowed = {c.category_id for c in db.scalars(select(Category)) if not is_protected(c) and c.category_id != COORDINATION_CATEGORY}
    out = [
        Case(h.grievance_id, "history", h.category_id, h.broad_location_taluka, h.broad_location_locality, h.submission_date,
             h.resolution_date if h.status in REPAIRED else None)
        for h in db.scalars(select(History).where(History.submission_date >= since))
        if h.category_id in allowed and h.broad_location_locality
    ]
    for t in db.scalars(select(Ticket).where(
        Ticket.category_id.is_not(None), Ticket.locality.is_not(None), Ticket.status != "REJECTED", Ticket.identity_protected.is_(False),
        Ticket.created_at >= dt.datetime.combine(since, dt.time(), dt.UTC),
    )):
        if t.category_id not in allowed:
            continue
        done = t.closed_at or (t.resolved_at if t.status in ("RESOLVED_PENDING_CONFIRMATION", "CLOSED") else None)
        out.append(Case(t.ticket_id, "ticket", t.category_id, t.taluka, t.locality, t.created_at.date(), done.date() if done else None,
                        str(t.incident_id) if t.incident_id else None))
    return sorted(out, key=lambda c: (c.filed, c.case_id))


def _groups(cases: list[Case]) -> list[Group]:
    groups: list[Group] = []
    for c in cases:
        g = next((g for g in groups if g.category_id == c.category_id and (not g.taluka or not c.taluka or g.taluka == c.taluka)
                  and same_locality(g.locality, c.locality, same_taluka=bool(g.taluka and g.taluka == c.taluka))), None)
        if g is None:
            groups.append(g := Group(c.category_id, c.taluka, c.locality))
        g.cases.append(c)
        g.taluka = g.taluka or c.taluka
    return groups


def episodes(cases: list[Case]) -> list[Episode]:
    """Cuts one place's complaints of one kind, oldest first, into episodes."""
    out: list[Episode] = []
    for c in cases:
        now = out[-1] if out else None
        same = now is not None and (
            (c.incident is not None and any(c.incident == x.incident for x in now.cases))  # the system already grouped them
            or (now.repaired is not None and c.filed <= now.repaired)  # reported while it was being repaired
            or (now.repaired is None and (c.filed - now.last_report).days <= settings.ROOT_CAUSE_SAME_INCIDENT_DAYS)  # still open, still fresh
        )
        if same:
            now.cases.append(c)
        else:
            out.append(Episode([c]))
    return out


def _season(eps: list[Episode]) -> str | None:
    """Says so when every episode began in the same part of the year, in more than one year."""
    months = sorted({e.started.month for e in eps})
    if len({e.started.year for e in eps}) < 2:
        return None
    for first in range(1, 13):
        span = [(first + i - 1) % 12 + 1 for i in range(4)]
        if all(m in span for m in months):
            return f"All of them began between {MONTHS[span[0] - 1]} and {MONTHS[span[-1] - 1]}, so the season may explain it as well as a hidden fault."
    return None


def _date(d: dt.date | None) -> str | None:
    return d.isoformat() if d else None


def analyse(db: Session, now: dt.datetime | None = None) -> dict:
    """Every place with a returning problem, and for contrast every place with one much-reported incident."""
    today = (now or dt.datetime.now(dt.UTC)).date()
    cases = _cases(db, today)
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    departments = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    by_place: dict[tuple, list[tuple[Group, list[Episode]]]] = {}
    cut = [(g, episodes(g.cases)) for g in _groups(cases)]
    for g, eps in cut:
        by_place.setdefault((g.taluka, g.locality), []).append((g, eps))
    recurring, single = [], []
    for g, eps in cut:
        category = categories[g.category_id]
        place = ", ".join(p for p in (g.locality, g.taluka) if p)
        # A return is an episode that began after the one before it was recorded as repaired.
        returns = [(a, b) for a, b in zip(eps, eps[1:]) if a.repaired is not None]
        listed = [{
            "number": i + 1, "started": _date(e.started), "repaired": _date(e.repaired), "reports": len(e.cases),
            "cases": [{"id": c.case_id, "source": c.source, "filed": _date(c.filed), "repaired": _date(c.repaired), "locality": c.locality} for c in e.cases],
            "days_after_previous_repair": (e.started - eps[i - 1].repaired).days if i and eps[i - 1].repaired else None,
        } for i, e in enumerate(eps)]
        base = {
            "category_id": g.category_id, "category": category.subcategory, "taluka": g.taluka, "locality": g.locality,
            "episodes": listed, "episode_count": len(eps), "report_count": len(g.cases),
        }
        if len(eps) >= settings.ROOT_CAUSE_MIN_EPISODES and returns:
            gaps = [(b.started - a.repaired).days for a, b in returns]
            # Other kinds of complaint at the same place soon after one of the repairs. No list of "related" kinds is
            # written down anywhere: whatever the records show is cited, and the officer judges the link.
            followed = []
            for other, other_eps in by_place.get((g.taluka, g.locality), []):
                if other is g:
                    continue
                for a, _ in returns:
                    for e in other_eps:
                        if 0 <= (e.started - a.repaired).days <= settings.ROOT_CAUSE_FOLLOW_DAYS and e.cases[0].case_id not in {f["case_id"] for f in followed}:
                            followed.append({"category": categories[other.category_id].subcategory, "case_id": e.cases[0].case_id,
                                             "filed": _date(e.started), "days_after_repair": (e.started - a.repaired).days, "repair_of": _date(a.repaired)})
            unrepaired = sum(1 for e in eps[:-1] if e.repaired is None)
            uncertainty = [
                f"{len(eps)} episodes is a small number; a problem can return {len(returns)} time{'s' if len(returns) != 1 else ''} by chance."
                if len(eps) < 5 else f"{len(eps)} episodes is a clear pattern, but it does not say what the cause is.",
                f"\"{g.locality}\" is a broad area. The records do not say that it was the same street, pipe or pole each time.",
            ]
            if unrepaired:
                uncertainty.append(f"{unrepaired} earlier episode{'s have' if unrepaired != 1 else ' has'} no recorded repair date, so it is not known whether the problem was fixed in between.")
            if any(c.source == "history" for c in g.cases):
                uncertainty.append("The older cases come from the loaded history file, which is demo data.")
            if season := _season(eps):
                uncertainty.append(season)
            department = departments.get(category.responsible_department_id, category.responsible_department_id)
            recurring.append(base | {
                "pattern": "recurring", "returns": len(returns), "gaps_days": gaps,
                "why": [
                    f"{category.subcategory} was reported in {place} in {len(eps)} separate episodes between {eps[0].started:%d %b %Y} and {eps[-1].started:%d %b %Y}.",
                    f"{len(returns)} time{'s' if len(returns) != 1 else ''} it came back after a recorded repair, {', '.join(str(d) for d in gaps)} days later.",
                    "Each repair closed the complaint, and the problem returned. That suggests the repairs treat a symptom and the cause is still there.",
                ],
                "followed_by": followed[:5], "uncertainty": uncertainty,
                "proposal": (f"Preventive inspection, for an officer to review: ask {department} to look for the cause of the repeated "
                             f"{category.subcategory.lower()} in {place}, instead of repairing it once more."),
                "department": department, "score": len(returns) * 10 + len(followed) + len(g.cases),
            })
        else:
            biggest = max(eps, key=lambda e: len(e.cases))
            recent = (today - biggest.last_report).days <= settings.RECURRENCE_WINDOW_DAYS
            if len(biggest.cases) >= settings.RECURRENCE_MIN_COUNT and recent:
                span = (biggest.last_report - biggest.started).days
                single.append(base | {
                    "pattern": "one_incident", "reports": len(biggest.cases),
                    # What the Incidents page calls it, when the system grouped these reports; the screen links there.
                    "incident": next((display_id(c.incident) for c in biggest.cases if c.incident), None),
                    "first_report": _date(biggest.started), "last_report": _date(biggest.last_report), "repaired": _date(biggest.repaired),
                    "why": [
                        f"{len(biggest.cases)} reports of {category.subcategory} in {place} {f"within {span} days" if span > 1 else "within a day"}, "
                        + ("and no repair was recorded in between." if biggest.repaired is None else "all before the repair was recorded."),
                        "With no repair between them, they count as one event reported by several people. That shows how many are affected, not that the problem returns.",
                        "Nothing here points to a hidden cause yet. If it comes back after the repair, it will be listed as recurring.",
                    ],
                    "score": len(biggest.cases),
                })
    return {
        "recurring": sorted(recurring, key=lambda r: -r["score"]),
        "one_incident": sorted(single, key=lambda r: -r["score"]),
        "rule": {"min_episodes": settings.ROOT_CAUSE_MIN_EPISODES, "lookback_days": settings.ROOT_CAUSE_LOOKBACK_DAYS,
                 "same_incident_days": settings.ROOT_CAUSE_SAME_INCIDENT_DAYS, "follow_days": settings.ROOT_CAUSE_FOLLOW_DAYS},
    }


def find(db: Session, category_id: str, taluka: str | None, locality: str, now: dt.datetime | None = None) -> dict | None:
    return next((r for r in analyse(db, now)["recurring"] if (r["category_id"], r["taluka"], r["locality"]) == (category_id, taluka, locality)), None)


def case_ids(pattern: dict) -> list[str]:
    return [c["id"] for e in pattern["episodes"] for c in e["cases"]]


def inspection_text(pattern: dict) -> str:
    """The words of the inspection case: every episode with its dates and case IDs, then what is not known."""
    place = ", ".join(p for p in (pattern["locality"], pattern["taluka"]) if p)
    lines = [f"Preventive inspection proposed: {pattern['category']} keeps returning in {place}."]
    for e in pattern["episodes"]:
        ids = ", ".join(c["id"] for c in e["cases"])
        lines.append(f"Episode {e['number']}: reported {e['started']}, " + (f"repaired {e['repaired']}" if e["repaired"] else "no repair recorded") + f" ({ids}).")
    for f in pattern["followed_by"]:
        lines.append(f"Also reported there, possibly unrelated: {f['category']} on {f['filed']}, {f['days_after_repair']} days after the repair of {f['repair_of']} ({f['case_id']}).")
    lines.append("Not certain: " + " ".join(pattern["uncertainty"]))
    return " ".join(lines)
