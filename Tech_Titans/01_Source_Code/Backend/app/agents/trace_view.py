"""What the public trace shows for each step (spec 13): decisions, rules, scores and case ids. Text from the complaint
appears only for a known, non-sensitive category."""
from __future__ import annotations

from typing import Any, NamedTuple

from app.agents.nodes.policy_gate import RULES
from app.agents.state import GraphState
from app.observability import WITHHELD
from app.services.incidents import display_id



class Agent(NamedTuple):
    """How one step appears in the public trace. `kind` is the Langfuse observation type, which sets its icon."""
    name: str
    kind: str
    role: str
    decides_with: str


# Keyed by the step name used in the graph and in the audit log, which stay as they are.
AGENTS = {
    "intake": Agent("Intake Agent", "agent", "Turns the citizen's words into a draft that the citizen confirms.", "AI model"),
    "classify": Agent("Classification Agent", "agent", "Proposes a category from the category master, with a confidence.",
                      "AI model, confidence computed in code"),
    "policy_gate": Agent("Policy Gate", "guardrail",
                         "Decides the lane from the flags of the category master and the confidence threshold.", "rules in code, no AI"),
    "case_memory": Agent("Case Memory Agent", "retriever",
                         "Retrieves similar past cases and summarises them as supporting evidence, not as a decision.",
                         "vector search, then AI model"),
    "dedup": Agent("Duplicate and Incident Agent", "span",
                   "Groups related complaints into one incident. Every ticket keeps its own number.", "similarity, place and time in code, no AI"),
    "decide_and_act": Agent("Action Agent", "agent", "Sets the priority and carries out what the lane allows, through tools.",
                            "rules in code, no AI"),
}
CITIZEN, OFFICER_OR_DEPARTMENT = "Citizen", "Officer queue or department"


def handoff(step: str, received_from: str, hands_to: str) -> dict:
    """Trace metadata of one step: who it is, who gave it its input and who gets its output."""
    agent = AGENTS[step]
    return {"agent": agent.name, "step": step, "role": agent.role, "decides_with": agent.decides_with,
            "received_from": received_from, "hands_to": hands_to}


def _text(state: GraphState, value: Any) -> Any:
    return value if state.get("text_public") else WITHHELD


def node_input(name: str, state: GraphState) -> dict:
    draft = state["draft"]
    if name == "classify":
        return {"language": draft["language"], "taluka": draft["taluka"], "complaint": "shown on the model call classify_agent when it may be public"}
    if name == "policy_gate":
        return {
            "category_id": state.get("category_id"), "confidence": state.get("classification_confidence"),
            "risk_signals": draft["risk_signals"], "injection_suspected": draft["injection_suspected"],
            "disputed": state.get("entry") == "dispute",
            "errors": state.get("errors", []),
        }
    if name in ("case_memory", "dedup"):
        return {
            "category_id": state.get("category_id"), "taluka": draft["taluka"],
            "complaint": _text(state, draft["description_redacted"]),
        }
    return {"route": state.get("route"), "rules": state.get("gate_rule_ids"), "urgency": draft["urgency"],
            "affected_scope": draft["affected_scope"]}


def node_output(name: str, state: GraphState) -> dict:
    """`state` already includes what the node returned."""
    if name == "classify":
        return {
            "category_id": state.get("category_id"), "confidence": state.get("classification_confidence"),
            "alternatives": state.get("alternatives"), "rationale": _text(state, state.get("classification_rationale")),
        }
    if name == "policy_gate":
        return {
            "route": state.get("route"), "primary_rule": (state.get("gate_rule_ids") or [None])[0],
            "rules": {r: RULES.get(r) for r in state.get("gate_rule_ids", [])}, "department_id": state.get("department_id"),
            "identity_protected": state.get("identity_protected"), "sla_days": state.get("sla_days"),
        }
    if name == "case_memory":
        return {
            "retrieved_cases": [
                {k: c[k] for k in ("grievance_id", "category_id", "similarity", "status", "duration_days")}
                for c in state.get("retrieved_cases", [])
            ],
            "evidence": _text(state, state.get("evidence_summary")),
        }
    if name == "dedup":
        incident = state.get("incident_id")
        return {"incident": incident and display_id(incident), "candidates": state.get("duplicate_candidates")}
    return {
        "route": state.get("route"), "priority": state.get("priority_label"), "priority_score": state.get("priority_score"),
        "actions_taken": state.get("actions_taken"), "reason": state.get("decision_reason"),
    }
