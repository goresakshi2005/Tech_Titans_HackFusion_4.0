"""The officer's assistant (docs/DECISIONS.md #196): the officer asks in words, typed or spoken, in English, Hindi
or Marathi. One language-model call picks a look-up; the look-up and the reply are code, so no number is invented.
Nothing here changes a complaint. Asked for a change, it prepares one for the officer to confirm (#197); the
confirmed change then goes through the same action endpoint as the buttons, with the same checks."""
from __future__ import annotations

import datetime as dt
import logging
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, Department, Ticket
from app.services import together
from app.services.aggregates import PROTECTED, UNCLASSIFIED, is_open, is_protected, local_day
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.llm import LLMUnavailable, ask_for_tools
from app.services.priority import LEVELS
from app.services.sla_predictor import assess_open_tickets
from app.services.status import TRANSITIONS, can_change
from app.tools.registry import ESCALATABLE

log = logging.getLogger(__name__)

LANGUAGES = ("en", "hi", "mr")
SHOWN = 10  # complaints in one reply; the count says how many there are in all
HISTORY_TURNS = 4
MAX_TEXT = 500
WAITING_FOR_OFFICER = ("SUBMITTED", "UNDER_REVIEW", "REOPENED")
STATUSES = sorted(TRANSITIONS)
# The pages of the officer console the assistant may open: the same paths the menu uses.
PAGES = ("dashboard", "queue", "incidents", "departments", "work-orders", "sla", "analytics", "hotspots", "audit", "policy")
GROUPS = ("department", "status", "priority", "category")
FILED = ("today", "yesterday", "last_7_days")
SORTS = ("priority", "newest", "oldest")
# What the officer may ask to be done to one complaint. Rejecting and closing are not here: they stay buttons.
ACTIONS = ("approve_assignment", "override_department", "set_priority", "escalate", "resolve")
MAX_ACTION_TEXT = 2000  # what the action endpoint takes for a note or a resolution
TICKET_ID = re.compile(r"\bnvr[\s\-]*0*(\d{1,6})\b", re.IGNORECASE)

# --- words ---------------------------------------------------------------------------------------------------

TEXT = {
    "en": {
        "hello": "Hello Officer! How can I help you with today's complaints?",
        "morning": "Good morning! Would you like an overview of today's complaints?",
        "thanks": "You're welcome! Tell me if you need anything else.",
        "help": "I can find complaints, show pending and overdue ones, list sensitive complaints, count complaints by department, track a complaint by its number, and open any page of the console.",
        "none": "No complaints match.",
        "list": "{n} complaints match.",
        "list_first": "{n} complaints match. Here are the first {k}.",
        "counts": "{n} complaints, counted by {group}.",
        "ticket": "{id} is {status}.",
        "no_ticket": "I could not find complaint {id}.",
        "overview": "{open} complaints are open. {waiting} wait for an officer, {overdue} are past the deadline, {sensitive} are sensitive, and {today} were filed today.",
        "page": "Opening {page}.",
        "unclear": "Sorry, I did not understand. Try “show pending complaints”, “overdue complaints by department” or “track NVR-000012”.",
        "read_only": "I cannot do that from here. Rejecting, closing and changing many complaints at once are done on the complaint itself.",
        "ask": {"approve_assignment": "Approve the assignment of {id} to {department}?", "override_department": "Change the department of {id} to {department}?",
                "set_priority": "Change the priority of {id} from {old} to {priority}?", "escalate": "Escalate {id} to the next level?",
                "resolve": "Propose this resolution for {id} to the citizen?"},
        "also": " Its {n} open duplicates will be updated too.",
        "need": {"department_id": "Which department? Please say its name.", "priority": "Which priority: LOW, MEDIUM, HIGH or CRITICAL?",
                 "reason": "Please also say the reason for escalating.", "resolution": "Please also say what was done, for the citizen.",
                 "ticket": "Which complaint? Please say its number, such as NVR-000012."},
        "cannot": "That cannot be done now: {id} is {status}.",
        "same": "{id} already has that value.",
        "down": "The assistant cannot understand requests right now. The pages of the console still work.",
        "unheard": "I could not hear that clearly. Please try again, or type it.",
        "no_voice": "Voice is not available right now. Please type your request.",
        "group": {"department": "department", "status": "status", "priority": "priority", "category": "category"},
    },
    "hi": {
        "hello": "नमस्ते अधिकारी जी! आज की शिकायतों में मैं आपकी क्या मदद करूँ?",
        "morning": "सुप्रभात! क्या आप आज की शिकायतों का सार देखना चाहेंगे?",
        "thanks": "आपका स्वागत है! और कुछ चाहिए तो बताइए।",
        "help": "मैं शिकायतें खोज सकता हूँ, लंबित और देरी वाली शिकायतें दिखा सकता हूँ, संवेदनशील शिकायतों की सूची दे सकता हूँ, विभाग के अनुसार गिनती बता सकता हूँ, नंबर से शिकायत ट्रैक कर सकता हूँ और कंसोल का कोई भी पेज खोल सकता हूँ।",
        "none": "कोई शिकायत नहीं मिली।",
        "list": "{n} शिकायतें मिलीं।",
        "list_first": "{n} शिकायतें मिलीं। पहली {k} नीचे दी गई हैं।",
        "counts": "कुल {n} शिकायतें, {group} के अनुसार।",
        "ticket": "{id} की स्थिति {status} है।",
        "no_ticket": "शिकायत {id} नहीं मिली।",
        "overview": "{open} शिकायतें खुली हैं। {waiting} अधिकारी की प्रतीक्षा में हैं, {overdue} की समय-सीमा निकल चुकी है, {sensitive} संवेदनशील हैं और आज {today} दर्ज हुईं।",
        "page": "{page} खोल रहा हूँ।",
        "unclear": "क्षमा करें, मैं समझ नहीं पाया। ऐसे पूछिए: “लंबित शिकायतें दिखाओ”, “विभाग के अनुसार देरी वाली शिकायतें” या “NVR-000012 ट्रैक करो”।",
        "read_only": "यह मैं यहाँ से नहीं कर सकता। शिकायत को अस्वीकार करना, बंद करना और कई शिकायतों को एक साथ बदलना शिकायत के पेज पर ही किया जाता है।",
        "ask": {"approve_assignment": "क्या {id} को {department} को सौंपने की मंज़ूरी दें?", "override_department": "क्या {id} का विभाग बदलकर {department} करें?",
                "set_priority": "क्या {id} की प्राथमिकता {old} से बदलकर {priority} करें?", "escalate": "क्या {id} को अगले स्तर पर भेजें?",
                "resolve": "क्या {id} के लिए यह समाधान नागरिक को भेजें?"},
        "also": " इसकी {n} खुली डुप्लिकेट शिकायतें भी बदलेंगी।",
        "need": {"department_id": "कौन सा विभाग? कृपया उसका नाम बताइए।", "priority": "कौन सी प्राथमिकता: LOW, MEDIUM, HIGH या CRITICAL?",
                 "reason": "कृपया आगे भेजने का कारण भी बताइए।", "resolution": "कृपया यह भी बताइए कि क्या काम किया गया, नागरिक के लिए।",
                 "ticket": "कौन सी शिकायत? कृपया उसका नंबर बताइए, जैसे NVR-000012।"},
        "cannot": "यह अभी नहीं हो सकता: {id} की स्थिति {status} है।",
        "same": "{id} में यह मान पहले से है।",
        "down": "सहायक अभी अनुरोध नहीं समझ पा रहा है। कंसोल के पेज सामान्य रूप से काम कर रहे हैं।",
        "unheard": "मैं ठीक से सुन नहीं पाया। कृपया दोबारा बोलें या टाइप करें।",
        "no_voice": "आवाज़ की सुविधा अभी उपलब्ध नहीं है। कृपया टाइप करें।",
        "group": {"department": "विभाग", "status": "स्थिति", "priority": "प्राथमिकता", "category": "श्रेणी"},
    },
    "mr": {
        "hello": "नमस्कार अधिकारी! आजच्या तक्रारींबाबत मी काय मदत करू?",
        "morning": "सुप्रभात! आजच्या तक्रारींचा आढावा पाहायचा आहे का?",
        "thanks": "आपले स्वागत आहे! आणखी काही हवे असल्यास सांगा.",
        "help": "मी तक्रारी शोधू शकतो, प्रलंबित आणि उशीर झालेल्या तक्रारी दाखवू शकतो, संवेदनशील तक्रारींची यादी देऊ शकतो, विभागानुसार संख्या सांगू शकतो, क्रमांकावरून तक्रार शोधू शकतो आणि कन्सोलचे कोणतेही पान उघडू शकतो.",
        "none": "एकही तक्रार सापडली नाही.",
        "list": "{n} तक्रारी सापडल्या.",
        "list_first": "{n} तक्रारी सापडल्या. पहिल्या {k} खाली दिल्या आहेत.",
        "counts": "एकूण {n} तक्रारी, {group}नुसार.",
        "ticket": "{id} ची स्थिती {status} आहे.",
        "no_ticket": "तक्रार {id} सापडली नाही.",
        "overview": "{open} तक्रारी खुल्या आहेत. {waiting} अधिकाऱ्याच्या प्रतीक्षेत आहेत, {overdue} ची मुदत संपली आहे, {sensitive} संवेदनशील आहेत आणि आज {today} दाखल झाल्या.",
        "page": "{page} उघडत आहे.",
        "unclear": "क्षमस्व, मला समजले नाही. असे विचारा: “प्रलंबित तक्रारी दाखव”, “विभागानुसार उशीर झालेल्या तक्रारी” किंवा “NVR-000012 शोध”.",
        "read_only": "हे मी इथून करू शकत नाही. तक्रार नाकारणे, बंद करणे आणि अनेक तक्रारी एकत्र बदलणे हे तक्रारीच्या पानावरच केले जाते.",
        "ask": {"approve_assignment": "{id} {department} कडे सोपवण्यास मंजुरी द्यायची का?", "override_department": "{id} चा विभाग बदलून {department} करायचा का?",
                "set_priority": "{id} चे प्राधान्य {old} वरून {priority} करायचे का?", "escalate": "{id} पुढील स्तरावर पाठवायची का?",
                "resolve": "{id} साठी हे निराकरण नागरिकाला पाठवायचे का?"},
        "also": " तिच्या {n} खुल्या डुप्लिकेट तक्रारीही बदलतील.",
        "need": {"department_id": "कोणता विभाग? कृपया त्याचे नाव सांगा.", "priority": "कोणते प्राधान्य: LOW, MEDIUM, HIGH की CRITICAL?",
                 "reason": "कृपया पुढे पाठवण्याचे कारणही सांगा.", "resolution": "कृपया काय काम झाले तेही सांगा, नागरिकासाठी.",
                 "ticket": "कोणती तक्रार? कृपया तिचा क्रमांक सांगा, उदा. NVR-000012."},
        "cannot": "हे आत्ता करता येणार नाही: {id} ची स्थिती {status} आहे.",
        "same": "{id} मध्ये ते मूल्य आधीच आहे.",
        "down": "सहाय्यक सध्या विनंती समजू शकत नाही. कन्सोलची पाने नेहमीप्रमाणे चालू आहेत.",
        "unheard": "मला नीट ऐकू आले नाही. कृपया पुन्हा बोला किंवा टाइप करा.",
        "no_voice": "आवाजाची सुविधा सध्या उपलब्ध नाही. कृपया टाइप करा.",
        "group": {"department": "विभागा", "status": "स्थिती", "priority": "प्राधान्या", "category": "श्रेणी"},
    },
}

# Small talk is answered by rules: no language-model call and no look-up.
SMALL_TALK = {
    "hello": {"hi", "hii", "hello", "hey", "hello officer", "namaste", "namaskar", "नमस्ते", "नमस्कार", "हेलो", "हैलो", "हाय",
              "good afternoon", "good evening", "शुभ संध्या", "शुभ दोपहर"},
    "morning": {"good morning", "सुप्रभात", "शुभ प्रभात", "गुड मॉर्निंग"},
    "thanks": {"thanks", "thank you", "thank you so much", "thanks a lot", "ok thanks", "ok thank you", "धन्यवाद", "शुक्रिया",
               "थैंक यू", "आभारी आहे", "धन्यवाद आहे"},
    "help": {"help", "what can you do", "what can you do for me", "how can you help", "how can you help me", "मदद", "मदत",
             "आप क्या कर सकते हैं", "तुम क्या कर सकते हो", "आप क्या कर सकते हो", "तुम्ही काय करू शकता", "तू काय करू शकतोस",
             "तू काय करू शकतेस"},
    # The officer's answer to a change the assistant prepared (docs/DECISIONS.md #197).
    "yes": {"yes", "yes please", "yes confirm", "confirm", "confirm it", "ok", "okay", "ok confirm", "do it", "go ahead", "हाँ", "हां", "जी हाँ",
            "जी हां", "हाँ करो", "पुष्टि करें", "पुष्टि करो", "कन्फर्म", "कन्फर्म करो", "कन्फर्म करें", "ठीक है", "होय", "हो", "पुष्टी करा", "कन्फर्म करा", "ठीक आहे"},
    "no": {"no", "cancel", "cancel it", "stop", "dont", "do not", "no thanks", "नहीं", "रद्द", "रद्द करें", "रद्द करो", "मत करो", "नको", "नाही", "रद्द करा"},
}
# With a complaint number, these words ask only to see it. Anything else ("approve NVR-000012") goes to the model.
TRACK_WORDS = {"track", "status", "show", "open", "find", "complaint", "ticket", "of", "the", "me", "please", "number", "no",
               "ट्रैक", "करो", "करें", "दिखाओ", "दिखाइए", "स्थिति", "शिकायत", "खोलो", "की", "का", "दाखव", "दाखवा", "शोध", "शोधा", "स्थिती", "तक्रार", "उघड", "उघडा", "ची", "चा"}
MARATHI = re.compile(r"आहे|आहेत|मला|दाखव|तक्रार|काय|कोणत्या|किती|आणि|नाही|सांग|उघड|आज(?:च्या|चे|ची)|नमस्कार|प्रलंबित|करू|मदत|शोध|पान|नुसार|करा|पाठव|मंजूर|द्या")
HINDI = re.compile(r"है|हैं|मुझे|दिखा|शिकायत|क्या|कितनी|कितने|और|नहीं|बता|खोल|आज (?:की|के|का)|नमस्ते|लंबित|पेंडिंग|मदद|ट्रैक|करो|अनुसार")
DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def detect_language(text: str) -> str:
    """Hindi and Marathi share a script, so their common words decide. Roman text is taken as English."""
    if not DEVANAGARI.search(text):
        return "en"
    return "mr" if len(MARATHI.findall(text)) > len(HINDI.findall(text)) else "hi"


def small_talk(text: str) -> str | None:
    plain = re.sub(r"[^\w\s\u0900-\u097F]", "", text.lower()).strip()
    plain = re.sub(r"\s+", " ", plain)
    return next((kind for kind, words in SMALL_TALK.items() if plain in words), None)


# --- what the language model may ask for ---------------------------------------------------------------------

def definitions(db: Session) -> list[dict]:
    """The tools, with the departments read from the database now (policy comes from data, never a fixed list)."""
    departments = [d.department_id for d in db.scalars(select(Department).order_by(Department.department_id))]
    filters = {
        "status": {"type": "string", "enum": STATUSES, "description": "One exact status. Leave out for every open complaint."},
        "department_id": {"type": "string", "enum": departments},
        "priority": {"type": "string", "enum": LEVELS},
        "lane": {"type": "string", "enum": ["auto", "human"], "description": "auto: handled by the AI. human: sent to an officer."},
        "only_sensitive": {"type": "boolean"},
        "only_overdue": {"type": "boolean", "description": "Past the deadline (SLA)."},
        "waiting_for_officer": {"type": "boolean"},
        "filed": {"type": "string", "enum": list(FILED), "description": "When the complaint was filed."},
        "include_finished": {"type": "boolean", "description": "Also closed and rejected complaints."},
    }
    return [
        {"name": "find_complaints", "description": "List complaints, or count them when group_by is given.",
         "input_schema": {"type": "object", "properties": filters | {
             "group_by": {"type": "string", "enum": list(GROUPS), "description": "Give counts per group instead of a list."},
             "sort": {"type": "string", "enum": list(SORTS)}}}},
        {"name": "track_complaint", "description": "Show one complaint by its number, such as NVR-000012.",
         "input_schema": {"type": "object", "properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]}},
        {"name": "overview", "description": "Today's numbers: open, waiting for an officer, overdue, sensitive, filed today.",
         "input_schema": {"type": "object", "properties": {}}},
        {"name": "open_page", "description": "Open a page of the officer console.",
         "input_schema": {"type": "object", "properties": {"page": {"type": "string", "enum": list(PAGES)}}, "required": ["page"]}},
        {"name": "propose_action", "description": "Prepare ONE change to ONE complaint for the officer to confirm. Nothing is changed by this.",
         "input_schema": {"type": "object", "required": ["action"], "properties": {
             "ticket_id": {"type": "string", "description": "The complaint's number. Leave out when the officer names none and none is known."},
             "action": {"type": "string", "enum": list(ACTIONS), "description": "approve_assignment: send it to the department. override_department: "
                        "change the department. set_priority: change the priority. escalate: raise it one level. resolve: tell the citizen it is fixed."},
             "department_id": {"type": "string", "enum": departments},
             "priority": {"type": "string", "enum": LEVELS},
             "text": {"type": "string", "description": "The officer's own words, unchanged: the reason for escalate, or what was done for resolve."}}}},
        {"name": "change_request", "description": "The officer asks for a change propose_action cannot make: reject, close, delete, or many complaints at once.",
         "input_schema": {"type": "object", "properties": {}}},
    ]


def clean(name: str, args: dict, db: Session) -> dict | None:
    """Only values the tool allows are kept: whatever the model sent, the look-up gets nothing else. None when the
    call cannot be run."""
    if name in ("overview", "change_request"):
        return {}
    if name == "open_page":
        return {"page": args["page"]} if args.get("page") in PAGES else None
    if name == "track_complaint":
        found = TICKET_ID.search(str(args.get("ticket_id", "")))
        return {"ticket_id": f"NVR-{int(found.group(1)):06d}"} if found else None
    departments = set(db.scalars(select(Department.department_id)))
    if name == "propose_action":
        if args.get("action") not in ACTIONS:
            return None
        found = TICKET_ID.search(str(args.get("ticket_id", "")))
        kept = {"action": args["action"]} | ({"ticket_id": f"NVR-{int(found.group(1)):06d}"} if found else {})
        kept |= {k: args[k] for k, values in (("department_id", departments), ("priority", LEVELS)) if args.get(k) in values}
        text = args.get("text").strip()[:MAX_ACTION_TEXT] if isinstance(args.get("text"), str) else ""
        return kept | ({"text": text} if text else {})
    if name != "find_complaints":
        return None
    allowed = {"status": STATUSES, "department_id": departments, "priority": LEVELS, "lane": ("auto", "human"),
               "filed": FILED, "group_by": GROUPS, "sort": SORTS}
    kept = {k: args[k] for k, values in allowed.items() if args.get(k) in values}
    kept |= {k: True for k in ("only_sensitive", "only_overdue", "waiting_for_officer", "include_finished") if args.get(k) is True}
    return kept


# --- the look-ups ---------------------------------------------------------------------------------------------

def _row(ticket: Ticket, category: Category | None, departments: dict[str, str], overdue: set[str]) -> dict:
    """What a list shows about one complaint. No name, contact detail or complaint text; no place when protected."""
    return {
        "ticket_id": ticket.ticket_id, "status": ticket.status, "priority": ticket.priority_label,
        "category": category.subcategory if category else None, "department": departments.get(ticket.department_id),
        "place": None if ticket.identity_protected or is_protected(category) else ", ".join(p for p in (ticket.locality, ticket.taluka) if p) or None,
        "created_at": ticket.created_at.isoformat(), "due_at": ticket.due_at.isoformat() if ticket.due_at else None,
        "overdue": ticket.ticket_id in overdue, "sensitive": ticket.identity_protected or is_protected(category),
    }


def _matching(db: Session, args: dict, now: dt.datetime) -> tuple[list[Ticket], dict[str, Category], set[str]]:
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    overdue = {t.ticket_id for t, risk in assess_open_tickets(db, now) if risk.overdue}
    today = local_day(now)
    days = {"today": {today}, "yesterday": {today - dt.timedelta(days=1)},
            "last_7_days": {today - dt.timedelta(days=n) for n in range(7)}}.get(args.get("filed", ""))
    found = []
    for t in db.scalars(select(Ticket)):
        category = categories.get(t.category_id)
        if args.get("status"):
            if t.status != args["status"]:
                continue
        elif not args.get("include_finished") and not is_open(t):
            continue
        if args.get("department_id") and t.department_id != args["department_id"]:
            continue
        if args.get("priority") and t.priority_label != args["priority"]:
            continue
        if args.get("lane") and t.route != args["lane"]:
            continue
        if args.get("only_sensitive") and not (t.identity_protected or is_protected(category)):
            continue
        if args.get("only_overdue") and t.ticket_id not in overdue:
            continue
        if args.get("waiting_for_officer") and not (t.route == "human" and t.status in WAITING_FOR_OFFICER):
            continue
        if days is not None and local_day(t.created_at) not in days:
            continue
        found.append(t)
    return found, categories, overdue


def find_complaints(db: Session, args: dict, language: str, now: dt.datetime) -> dict:
    words = TEXT[language]
    found, categories, overdue = _matching(db, args, now)
    departments = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    if not found:
        return {"kind": "text", "text": words["none"], "total": 0}
    group = args.get("group_by")
    if group:
        def label(t: Ticket) -> str:
            category = categories.get(t.category_id)
            if group == "department":
                return departments.get(t.department_id) or "None"
            if group == "category":  # protected kinds are never broken down further (docs/DECISIONS.md #115)
                return PROTECTED if is_protected(category) or t.identity_protected else category.subcategory if category else UNCLASSIFIED
            return t.status if group == "status" else t.priority_label
        counts = Counter(label(t) for t in found)
        late = Counter(label(t) for t in found if t.ticket_id in overdue)
        return {
            "kind": "counts", "group": group, "total": len(found),
            "text": words["counts"].format(n=len(found), group=words["group"][group]),
            "counts": [{"label": name, "count": n, "overdue": late[name]} for name, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))],
        }
    rank = {label: i for i, label in enumerate(LEVELS)}
    order = {
        "newest": lambda t: (-t.created_at.timestamp(), t.ticket_id),
        "oldest": lambda t: (t.created_at.timestamp(), t.ticket_id),
        "priority": lambda t: (-rank.get(t.priority_label, -1), -float(t.priority_score), t.created_at.timestamp(), t.ticket_id),
    }[args.get("sort", "priority")]
    shown = sorted(found, key=order)[:SHOWN]
    return {
        "kind": "list", "total": len(found),
        "text": words["list" if len(found) <= SHOWN else "list_first"].format(n=len(found), k=SHOWN),
        "rows": [_row(t, categories.get(t.category_id), departments, overdue) for t in shown],
    }


def track_complaint(db: Session, args: dict, language: str, now: dt.datetime) -> dict:
    ticket = db.get(Ticket, args["ticket_id"])
    if ticket is None:
        return {"kind": "text", "text": TEXT[language]["no_ticket"].format(id=args["ticket_id"]), "total": 0}
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    departments = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    overdue = {t.ticket_id for t, risk in assess_open_tickets(db, now) if risk.overdue}
    return {"kind": "ticket", "total": 1, "text": TEXT[language]["ticket"].format(id=ticket.ticket_id, status=ticket.status),
            "ticket": _row(ticket, category, departments, overdue)}


def overview(db: Session, args: dict, language: str, now: dt.datetime) -> dict:
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    tickets = db.scalars(select(Ticket)).all()
    today = local_day(now)
    numbers = {
        "open": sum(is_open(t) for t in tickets),
        "waiting": sum(t.route == "human" and t.status in WAITING_FOR_OFFICER for t in tickets),
        "overdue": sum(risk.overdue for _, risk in assess_open_tickets(db, now)),
        "sensitive": sum(is_open(t) and (t.identity_protected or is_protected(categories.get(t.category_id))) for t in tickets),
        "today": sum(local_day(t.created_at) == today for t in tickets),
    }
    return {"kind": "overview", "total": numbers["open"], "text": TEXT[language]["overview"].format(**numbers), "numbers": numbers}


def open_page(db: Session, args: dict, language: str, now: dt.datetime) -> dict:
    return {"kind": "navigate", "total": 0, "page": args["page"], "text": TEXT[language]["page"].format(page=PAGE_NAMES[args["page"]])}


PAGE_NAMES = {"dashboard": "Dashboard", "queue": "Review queue", "incidents": "Incidents", "departments": "Departments",
              "work-orders": "Work orders", "sla": "SLA board", "analytics": "Analytics", "hotspots": "Hotspots",
              "audit": "Audit log", "policy": "Policy updates"}
def propose_action(db: Session, args: dict, language: str, now: dt.datetime) -> dict:
    """A change, prepared and not made (docs/DECISIONS.md #197). The reply asks the officer to confirm; the officer's
    confirmation then goes to the action endpoint, which checks everything again and writes the officer's audit row.
    What is checked here only saves the officer a refusal there."""
    words = TEXT[language]
    said = lambda text: {"kind": "text", "total": 0, "text": text}  # noqa: E731
    if "ticket_id" not in args:
        return said(words["need"]["ticket"])
    ticket = db.get(Ticket, args["ticket_id"])
    if ticket is None:
        return said(words["no_ticket"].format(id=args["ticket_id"]))
    action, status = args["action"], ticket.status
    departments = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    department_id = args.get("department_id") or (ticket.department_id if action == "approve_assignment" else None)
    allowed = {
        "approve_assignment": can_change(status, "ASSIGNED"),
        "override_department": status in ("SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED"),
        "set_priority": status not in ("CLOSED", "REJECTED"),
        "escalate": status in ESCALATABLE,
        "resolve": can_change(status, "RESOLVED_PENDING_CONFIRMATION"),
    }[action]
    if not allowed:
        return said(words["cannot"].format(id=ticket.ticket_id, status=status))
    missing = ("department_id" if action in ("approve_assignment", "override_department") and not department_id else
               "priority" if action == "set_priority" and "priority" not in args else
               "reason" if action == "escalate" and "text" not in args else
               "resolution" if action == "resolve" and "text" not in args else None)
    if missing:
        return said(words["need"][missing])
    if (action == "set_priority" and args["priority"] == ticket.priority_label) or (action == "override_department" and department_id == ticket.department_id):
        return said(words["same"].format(id=ticket.ticket_id))
    # The body the action endpoint takes, ready to send as it is.
    body = {"action": action} | {
        "approve_assignment": {"department_id": department_id}, "override_department": {"department_id": department_id},
        "set_priority": {"priority": args.get("priority")}, "escalate": {"note": args.get("text")}, "resolve": {"resolution_text": args.get("text")},
    }[action]
    _, duplicates = together.others(db, ticket)
    also = sum(is_open(t) for t in duplicates)
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    overdue = {t.ticket_id for t, risk in assess_open_tickets(db, now) if risk.overdue}
    question = words["ask"][action].format(id=ticket.ticket_id, department=departments.get(department_id), old=ticket.priority_label, priority=args.get("priority"))
    return {
        "kind": "confirm", "total": 1, "text": question + (words["also"].format(n=also) if also else ""),
        "ticket": _row(ticket, category, departments, overdue),
        "proposal": {"ticket_id": ticket.ticket_id, "body": body, "department": departments.get(department_id) if "department_id" in body else None,
                     "also": also},
    }


def change_request(db: Session, args: dict, language: str, now: dt.datetime) -> dict:
    """Rejecting, closing and changes to many complaints stay with the buttons, where each is confirmed and logged."""
    return {"kind": "text", "total": 0, "text": TEXT[language]["read_only"]}


RUN = {"change_request": change_request, "propose_action": propose_action, "find_complaints": find_complaints, "track_complaint": track_complaint, "overview": overview, "open_page": open_page}


def keyterms(db: Session) -> list[str]:
    """Words a spoken request is likely to contain, for the speech-to-text service."""
    return sorted({d.department_name for d in db.scalars(select(Department))})


# --- one request ----------------------------------------------------------------------------------------------

def _question(db: Session, text: str, history: list[dict], now: dt.datetime, current: str | None = None) -> str:
    departments = "; ".join(f"{d.department_id} = {d.department_name}" for d in db.scalars(select(Department).order_by(Department.department_id)))
    lines = [f"Today: {local_day(now).isoformat()}", f"Departments: {departments}"]
    earlier = [h for h in history[-HISTORY_TURNS:] if isinstance(h, dict) and h.get("tool") in RUN]
    if earlier:
        lines.append("Earlier in this conversation, oldest first:")
        for h in earlier:
            cleaned = clean(h["tool"], h.get("args") if isinstance(h.get("args"), dict) else {}, db)
            shown = [s for s in (h.get("shown") or []) if isinstance(s, str) and TICKET_ID.fullmatch(s)][:SHOWN]
            lines.append(f"- request: {h['tool']} {cleaned or {}}" + (f"; complaints shown, in order: {', '.join(shown)}" if shown else ""))
    if current and TICKET_ID.fullmatch(current):
        lines.append(f"The complaint open on the officer's screen (\"this complaint\"): {current}")
    lines.append(f"The officer now says: {mask_pii(text)}")
    return "\n".join(lines)


def answer(db: Session, text: str, *, role: str, language: str = "auto", history: list[dict] | None = None,
           by_voice: bool = False, now: dt.datetime | None = None, current: str | None = None) -> dict:
    """One request from the officer, one reply. The caller commits (an audit row is written when a look-up ran or
    the language model was asked)."""
    now = now or dt.datetime.now(dt.UTC)
    text = text.strip()[:MAX_TEXT]
    language = language if language in LANGUAGES else detect_language(text)
    words = TEXT[language]
    reply = {"language": language, "heard": text if by_voice else None, "tool": None}
    kind = small_talk(text)
    if kind in ("yes", "no"):  # the answer to a prepared change: the officer's screen knows which one, if any
        return reply | {"kind": "answer", "answer": kind, "text": "", "total": 0}
    if kind:
        return reply | {"kind": "text", "text": words[kind], "total": 0}

    # A complaint number alone needs no language model.
    numbers = TICKET_ID.findall(text)
    model = None
    rest = re.sub(r"[^\w\s\u0900-\u097F]", " ", TICKET_ID.sub(" ", text.lower())).split()
    if len(numbers) == 1 and all(word in TRACK_WORDS for word in rest):
        name, args = "track_complaint", {"ticket_id": f"NVR-{int(numbers[0]):06d}"}
    else:
        try:
            asked = ask_for_tools("officer_assistant", _question(db, text, history or [], now, current), definitions(db))
        except LLMUnavailable as exc:
            log.warning("assistant: language model unavailable (%s)", exc.code)
            write_audit(db, actor_type="AI_SYSTEM", actor_id="officer_assistant", step="officer_assistant", action="llm_unavailable",
                        reason=f"The officer asked the assistant, but the language model did not answer ({exc.code}). Nothing was looked up or changed.",
                        model=settings.llm_model, output={"language": language, "by_voice": by_voice, "asked_by": role})
            return reply | {"kind": "text", "text": words["down"], "total": 0}
        model = settings.llm_model
        name, raw = asked[0] if asked else ("", {})
        args = clean(name, raw, db) if name in RUN else None
        if args is None:
            write_audit(db, actor_type="AI_SYSTEM", actor_id="officer_assistant", step="officer_assistant", action="not_understood",
                        reason="The officer asked the assistant; no look-up fitted the request. Nothing was looked up or changed.",
                        model=model, output={"language": language, "by_voice": by_voice, "asked_by": role})
            return reply | {"kind": "text", "text": words["unclear"], "total": 0}

    result = RUN[name](db, args, language, now)
    write_audit(db, actor_type="AI_SYSTEM", actor_id="officer_assistant", step="officer_assistant", action=name,
                reason="The officer asked the assistant for a change it does not make; nothing was changed." if name == "change_request"
                else "The officer asked the assistant for a change; it prepared one for the officer to confirm. Nothing was changed." if result["kind"] == "confirm"
                else "The officer asked the assistant in words; it ran one read-only look-up. Nothing was changed.",
                ticket_id=args.get("ticket_id") if result["kind"] in ("ticket", "confirm") else None, model=model,
                # The officer's own words (a reason, a resolution) are not kept here: only how long they were.
                output={"tool": name, "args": {k: v for k, v in args.items() if k != "text"} | ({"text_characters": len(args["text"])} if "text" in args else {}),
                        "results": result["total"], "prepared": result["kind"] == "confirm", "language": language, "by_voice": by_voice, "asked_by": role})
    return reply | result | {"tool": {"name": name, "args": args}}
