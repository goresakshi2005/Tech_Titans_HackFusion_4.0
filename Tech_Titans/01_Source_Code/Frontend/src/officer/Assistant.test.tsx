import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ConfirmCard, ReplyView, turns, WORDS } from "./Assistant";
import type { AssistantReply, AssistantRow } from "./api";

const row = (over: Partial<AssistantRow> = {}): AssistantRow => ({
  ticket_id: "NVR-000012", status: "UNDER_REVIEW", priority: "HIGH", category: "Pothole", department: "Public Works", place: "Vazirabad, Nanded",
  created_at: "2026-12-29T05:00:00+00:00", due_at: "2026-12-30T05:00:00+00:00", overdue: true, sensitive: false, ...over,
});
const reply = (over: Partial<AssistantReply>): AssistantReply => ({ language: "en", heard: null, text: "", total: 0, tool: null, kind: "text", ...over });
const html = (r: AssistantReply) => renderToStaticMarkup(<ReplyView reply={r} onOpen={() => {}} />);

describe("the officer's assistant", () => {
  it("shows a list as a table, with the system's own status words in every language", () => {
    const en = html(reply({ kind: "list", rows: [row(), row({ ticket_id: "NVR-000013", sensitive: true, place: null, overdue: false })] }));
    expect(en.match(/data-testid="assistant-row"/g)).toHaveLength(2);
    for (const text of ["NVR-000012", "UNDER_REVIEW", "HIGH", "Pothole", "Public Works", "Vazirabad, Nanded", "Overdue", "Sensitive"]) expect(en).toContain(text);
    const mr = html(reply({ language: "mr", kind: "list", rows: [row()] }));
    for (const text of ["UNDER_REVIEW", "HIGH", "NVR-000012", WORDS.mr.columns.due, WORDS.mr.late]) expect(mr).toContain(text);
  });

  it("shows counts, one complaint and today's numbers", () => {
    const counts = html(reply({ kind: "counts", counts: [{ label: "Water Supply", count: 7, overdue: 2 }] }));
    expect(counts).toContain('data-testid="assistant-counts"');
    expect(counts).toContain("Water Supply");
    expect(html(reply({ kind: "ticket", ticket: row() }))).toContain('data-testid="assistant-table"');
    const numbers = html(reply({ language: "hi", kind: "overview", numbers: { open: 69, waiting: 12, overdue: 62, sensitive: 11, today: 4 } }));
    for (const text of ["69", "62", WORDS.hi.numbers.waiting]) expect(numbers).toContain(text);
    expect(html(reply({ kind: "text", text: "Hello" }))).toBe("");
  });

  it("shows a prepared change with what will be sent, and the buttons only until it is answered", () => {
    const r = reply({ kind: "confirm", text: "Escalate NVR-000012 to the next level?", ticket: row(), proposal: { ticket_id: "NVR-000012", body: { action: "escalate", note: "No reply for a week" }, department: null, also: 0 } });
    expect(html(r)).toContain("NVR-000012"); // the complaint is shown above the card
    const card = (outcome?: "working" | "done" | "cancelled" | "refused") => renderToStaticMarkup(<ConfirmCard reply={r} outcome={outcome} onConfirm={() => {}} onCancel={() => {}} />);
    for (const text of ['data-testid="assistant-yes"', 'data-testid="assistant-no"', "No reply for a week", WORDS.en.note, 'data-outcome="waiting"']) expect(card()).toContain(text);
    for (const outcome of ["working", "done", "cancelled", "refused"] as const) expect(card(outcome)).not.toContain('data-testid="assistant-yes"');
    expect(card("cancelled")).toContain(WORDS.en.cancelled);
    expect(renderToStaticMarkup(<ConfirmCard reply={{ ...r, language: "mr" }} onConfirm={() => {}} onCancel={() => {}} />)).toContain(WORDS.mr.confirm);
  });

  it("sends the last requests for a follow-up, with what was shown", () => {
    const tool = { name: "find_complaints", args: { only_overdue: true } };
    const messages = [
      { id: 1, mine: true, text: "overdue" },
      { id: 2, mine: false, text: "2 match", reply: reply({ kind: "list", tool, rows: [row(), row({ ticket_id: "NVR-000013" })] }) },
      { id: 3, mine: false, text: "Hello", reply: reply({}) },
      { id: 4, mine: false, text: "Escalate?", reply: reply({ kind: "confirm", tool: { name: "propose_action", args: {} }, ticket: row() }) }, // not a look-up
    ];
    expect(turns(messages)).toEqual([{ tool: "find_complaints", args: { only_overdue: true }, shown: ["NVR-000012", "NVR-000013"] }]);
  });
});
