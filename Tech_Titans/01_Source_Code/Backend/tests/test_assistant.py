"""The officer's assistant (docs/DECISIONS.md #196): ask in words, get a list, counts, one complaint or a page.
The language model only picks the look-up; what it may pick, and every word and number of the reply, is code."""
import json

import pytest
from sqlalchemy import select

from app.db.models import AuditLog, Department
from app.services import assistant, stt
from app.services.llm import LLMUnavailable
from tests.test_graph import CHILD, OFFICER, category, draft


@pytest.fixture
def model(monkeypatch):
    """Stands in for the language model: `model.picks(tool, args)` sets its answer, `model.asked` keeps what it was sent."""
    class Fake:
        asked: list[str] = []
        answer: object = []

        def picks(self, name, **args):
            self.answer = [(name, args)]

    fake = Fake()
    fake.asked = []

    def ask(prompt, user, tools):
        fake.asked.append(user)
        if isinstance(fake.answer, Exception):
            raise fake.answer
        return fake.answer

    monkeypatch.setattr(assistant, "ask_for_tools", ask)
    return fake


def ask(client, text, **body):
    r = client.post("/api/assistant", json={"text": text, **body}, headers=OFFICER)
    assert r.status_code == 200, r.text
    return r.json()


def test_an_officer_token_is_needed(client):
    assert client.post("/api/assistant", json={"text": "hi"}).status_code == 401


@pytest.mark.parametrize("text, language, kind", [
    ("Hi", "en", "hello"), ("Good morning.", "en", "morning"), ("Thank you!", "en", "thanks"), ("What can you do?", "en", "help"),
    ("नमस्ते", "hi", "hello"), ("आप क्या कर सकते हैं?", "hi", "help"), ("नमस्कार", "mr", "hello"), ("तुम्ही काय करू शकता?", "mr", "help"),
])
def test_small_talk_is_answered_without_the_model_or_a_look_up(client, model, db, text, language, kind):
    before = len(db.scalars(select(AuditLog).where(AuditLog.step == "officer_assistant")).all())
    reply = ask(client, text)
    assert reply["language"] == language and reply["text"] == assistant.TEXT[language][kind] and reply["tool"] is None
    assert model.asked == [] and len(db.scalars(select(AuditLog).where(AuditLog.step == "officer_assistant")).all()) == before


def test_a_list_comes_from_the_database_and_names_nobody(client, model, file_ticket, db):
    a = file_ticket(draft(), category("C001"))
    child = file_ticket(draft(**CHILD), category("C018", 0.96))
    model.picks("find_complaints", sort="newest")
    reply = ask(client, "show pending complaints")
    rows = {r["ticket_id"]: r for r in reply["rows"]}
    assert reply["kind"] == "list" and reply["total"] >= 2 and {a.id, child.id} <= set(rows)
    assert set(rows[a.id]) == {"ticket_id", "status", "priority", "category", "department", "place", "created_at", "due_at", "overdue", "sensitive"}
    assert rows[a.id]["place"] == "Vazirabad, Nanded" and rows[a.id]["sensitive"] is False
    assert rows[child.id]["place"] is None and rows[child.id]["sensitive"] is True  # no place for a protected complaint
    assert "Ramesh" not in json.dumps(reply) and "9876543210" not in json.dumps(reply)
    row = db.scalars(select(AuditLog).where(AuditLog.step == "officer_assistant").order_by(AuditLog.audit_id.desc())).first()
    assert (row.actor_type, row.action) == ("AI_SYSTEM", "find_complaints") and row.output["results"] == reply["total"]
    assert "show pending" not in json.dumps(row.output) and row.input_summary is None  # the officer's words are not kept
    only = ask(client, "sensitive ones", history=[{"tool": "find_complaints", "args": {"sort": "newest"}, "shown": [a.id, child.id]}])
    assert f"complaints shown, in order: {a.id}, {child.id}" in model.asked[-1] and only["tool"]["name"] == "find_complaints"


def test_filters_and_counts(client, model, file_ticket, db):
    a = file_ticket(draft(), category("C001"))
    department = a.packet()["department"]["id"]
    name = db.get(Department, department).department_name
    model.picks("find_complaints", department_id=department, group_by="department", only_sensitive=False)
    reply = ask(client, "department wise for this department")
    assert reply["kind"] == "counts" and [c["label"] for c in reply["counts"]] == [name] and reply["counts"][0]["count"] == reply["total"]
    assert reply["tool"]["args"] == {"department_id": department, "group_by": "department"}
    model.picks("find_complaints", only_sensitive=True, group_by="category")
    file_ticket(draft(**CHILD), category("C018", 0.96))
    assert [c["label"] for c in ask(client, "sensitive by category")["counts"]] == ["Protected categories"]
    model.picks("find_complaints", status="CLOSED", filed="yesterday")
    assert ask(client, "closed yesterday")["text"] == assistant.TEXT["en"]["none"]


def test_what_the_model_sends_is_checked(client, model, file_ticket):
    file_ticket(draft(), category("C001"))
    model.picks("find_complaints", status="DELETED", department_id="'; DROP TABLE tickets", priority="HUGE", limit=10_000, sort="newest")
    assert ask(client, "anything")["tool"]["args"] == {"sort": "newest"}
    for name, args in (("update_status", {"new_status": "CLOSED"}), ("open_page", {"page": "../admin"}), ("track_complaint", {"ticket_id": "all"})):
        model.picks(name, **args)
        reply = ask(client, "close everything")
        assert reply["text"] == assistant.TEXT["en"]["unclear"] and reply["tool"] is None
    model.picks("change_request")
    reply = ask(client, "close NVR-000001 and all the others")
    assert reply["text"] == assistant.TEXT["en"]["read_only"] and reply["kind"] == "text"
    model.answer = []
    assert ask(client, "sing a song")["text"] == assistant.TEXT["en"]["unclear"]


def test_a_complaint_number_needs_no_model(client, model, file_ticket):
    a = file_ticket(draft(), category("C001"))
    number = int(a.id.split("-")[1])
    for text in (a.id, f"track nvr {number}", f"NVR-{number} status"):
        reply = ask(client, text)
        assert reply["kind"] == "ticket" and reply["ticket"]["ticket_id"] == a.id and a.id in reply["text"]
    assert model.asked == []
    assert ask(client, "NVR-999999")["text"] == assistant.TEXT["en"]["no_ticket"].format(id="NVR-999999")


def test_overview_page_and_the_three_languages(client, model, file_ticket):
    file_ticket(draft(), category("C001"))
    model.picks("overview")
    reply = ask(client, "आज की स्थिति बताओ")
    assert reply["language"] == "hi" and reply["kind"] == "overview" and str(reply["numbers"]["open"]) in reply["text"] and "शिकायतें" in reply["text"]
    reply = ask(client, "आजचा आढावा सांग")
    assert reply["language"] == "mr" and "तक्रारी" in reply["text"]
    assert ask(client, "today's summary", language="mr")["language"] == "mr"  # the officer's own choice wins
    model.picks("open_page", page="sla")
    reply = ask(client, "open the SLA board")
    assert (reply["kind"], reply["page"], reply["text"]) == ("navigate", "sla", "Opening SLA board.")


def test_the_console_still_answers_when_the_model_is_down(client, model, db):
    model.answer = LLMUnavailable("timeout")
    assert ask(client, "show pending complaints")["text"] == assistant.TEXT["en"]["down"]
    row = db.scalars(select(AuditLog).where(AuditLog.step == "officer_assistant").order_by(AuditLog.audit_id.desc())).first()
    assert row.action == "llm_unavailable" and "timeout" in row.reason


def test_a_spoken_request(client, model, file_ticket, monkeypatch):
    file_ticket(draft(), category("C001"))
    model.picks("overview")
    monkeypatch.setattr(stt, "transcribe", lambda audio, keyterms=None: stt.Transcript("मला आजचा आढावा दाखव", 0.9, "fake"))
    send = lambda **data: client.post("/api/assistant/voice", files={"audio": ("a.webm", b"x" * 100, "audio/webm")}, data=data, headers=OFFICER)  # noqa: E731
    reply = send(history="[]").json()
    assert reply["heard"] == "मला आजचा आढावा दाखव" and reply["language"] == "mr" and reply["kind"] == "overview"

    def unclear(audio, keyterms=None):
        raise stt.BadAudio("no speech was heard")
    monkeypatch.setattr(stt, "transcribe", unclear)
    assert send(language="hi").json()["text"] == assistant.TEXT["hi"]["unheard"]

    def off(audio, keyterms=None):
        raise stt.STTUnavailable("not_configured")
    monkeypatch.setattr(stt, "transcribe", off)
    assert send().json()["text"] == assistant.TEXT["en"]["no_voice"]
    assert client.post("/api/assistant/voice", data={"language": "en"}, headers=OFFICER).status_code == 422


# --- step 2: a change is prepared, the officer confirms it (docs/DECISIONS.md #197) --------------------------------

def last_audit(db):
    return db.scalars(select(AuditLog).where(AuditLog.step == "officer_assistant").order_by(AuditLog.audit_id.desc())).first()


def test_a_change_is_prepared_and_made_only_by_the_officers_confirmation(client, model, file_ticket, db):
    t = file_ticket(draft(), category("C001", 0.5))  # waits for an officer
    department = t.packet()["department"]
    model.picks("propose_action", ticket_id=t.id, action="approve_assignment")
    reply = ask(client, f"approve {t.id}")
    assert reply["kind"] == "confirm" and reply["text"] == f"Approve the assignment of {t.id} to {department['name']}?"
    assert reply["proposal"] == {"ticket_id": t.id, "body": {"action": "approve_assignment", "department_id": department["id"]},
                                 "department": department["name"], "also": 0}
    assert t.packet()["status"] == "UNDER_REVIEW"  # asking changed nothing
    row = last_audit(db)
    assert (row.action, row.ticket_id, row.output["prepared"]) == ("propose_action", t.id, True) and "Nothing was changed" in row.reason
    # The officer confirms: the proposal's body goes to the same endpoint as the button, as it is.
    done = client.post(f"/api/review/{t.id}/action", json=reply["proposal"]["body"], headers=OFFICER)
    assert done.status_code == 200 and done.json()["status"] == "ASSIGNED"
    db.expire_all()
    assert db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "officer:approve_assignment")).one().actor_type == "HUMAN_OFFICER"
    # Now it is ASSIGNED, so the same request is refused before any card is shown.
    assert ask(client, f"approve {t.id}")["text"] == assistant.TEXT["en"]["cannot"].format(id=t.id, status="ASSIGNED")


def test_each_change_asks_for_what_it_needs(client, model, file_ticket, db):
    t = file_ticket(draft(), category("C001", 0.5))
    words = assistant.TEXT["en"]
    other = next(d for d in db.scalars(select(Department).order_by(Department.department_id)) if d.department_id != t.packet()["department"]["id"])
    for args, text in (
        ({"action": "set_priority"}, words["need"]["priority"]),
        ({"action": "set_priority", "priority": "URGENT"}, words["need"]["priority"]),
        ({"action": "set_priority", "priority": t.packet()["priority_label"]}, words["same"].format(id=t.id)),
        ({"action": "override_department"}, words["need"]["department_id"]),
        ({"action": "override_department", "department_id": "D999"}, words["need"]["department_id"]),
        ({"action": "escalate"}, words["need"]["reason"]),
        ({"action": "resolve", "text": "   "}, words["need"]["resolution"]),
    ):
        model.picks("propose_action", ticket_id=t.id, **args)
        reply = ask(client, f"change {t.id} please")
        assert (reply["kind"], reply["text"]) == ("text", text), args
    model.picks("propose_action", action="escalate", text="No reply for a week")
    assert ask(client, "escalate it, no reply for a week")["text"] == words["need"]["ticket"]
    assert ask(client, "escalate it, no reply for a week", current_ticket=t.id)["text"] == words["need"]["ticket"]  # the model named none
    assert f'("this complaint"): {t.id}' in model.asked[-1]
    model.picks("propose_action", ticket_id="NVR-999999", action="escalate", text="late")
    assert ask(client, "escalate NVR-999999, it is late")["text"] == words["no_ticket"].format(id="NVR-999999")

    new = next(p for p in ("HIGH", "LOW") if p != t.packet()["priority_label"])
    model.picks("propose_action", ticket_id=t.id, action="set_priority", priority=new)
    reply = ask(client, f"make {t.id} {new}")
    assert reply["proposal"]["body"] == {"action": "set_priority", "priority": new} and new in reply["text"]
    model.picks("propose_action", ticket_id=t.id, action="override_department", department_id=other.department_id)
    reply = ask(client, f"move {t.id}")
    assert reply["proposal"]["body"] == {"action": "override_department", "department_id": other.department_id} and other.department_name in reply["text"]
    model.picks("propose_action", ticket_id=t.id, action="escalate", text="No reply for a week, call 9876543210")
    reply = ask(client, f"escalate {t.id}")
    assert reply["proposal"]["body"] == {"action": "escalate", "note": "No reply for a week, call 9876543210"}
    out = last_audit(db).output  # the officer's words are not kept by the assistant, only their length
    assert out["args"] == {"action": "escalate", "ticket_id": t.id, "text_characters": 36} and "9876543210" not in json.dumps(out)
    for refused in ({"action": "reject", "ticket_id": t.id}, {"action": "close_unconfirmed", "ticket_id": t.id}, {"ticket_id": t.id}):
        model.picks("propose_action", **refused)
        assert ask(client, f"reject {t.id} now")["text"] == words["unclear"]
    assert t.packet()["status"] == "UNDER_REVIEW"


def test_the_card_says_when_duplicates_follow_and_speaks_the_officers_language(client, model, file_ticket):
    from tests.test_dedup import leak
    a, b, c = (file_ticket(leak(i), category("C003", 0.5)) for i in range(3))
    a.act("confirm_incident")
    model.picks("propose_action", ticket_id=a.id, action="approve_assignment")
    reply = ask(client, f"{a.id} मंजूर कर", language="mr")
    assert reply["proposal"]["also"] == 2 and reply["text"].endswith(assistant.TEXT["mr"]["also"].format(n=2)) and a.id in reply["text"]
    done = client.post(f"/api/review/{a.id}/action", json=reply["proposal"]["body"], headers=OFFICER).json()
    assert done["also_applied"]["applied"] == [b.id, c.id]


@pytest.mark.parametrize("text, answer", [("Yes", "yes"), ("confirm", "yes"), ("हाँ", "yes"), ("होय", "yes"), ("No", "no"), ("cancel", "no"), ("नहीं", "no"), ("नको", "no")])
def test_yes_and_no_are_passed_back_without_the_model(client, model, text, answer):
    reply = ask(client, text)
    assert (reply["kind"], reply["answer"], reply["tool"]) == ("answer", answer, None) and model.asked == []
