import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Badge, Button, DataTable, EmptyState, Field, Notice } from "./kit";
import { ConfidenceMeter, PriorityChip, RiskChip, RouteChip, StatusPill, label } from "./status";
import { FileMovement, Stamp } from "./File";

const html = renderToStaticMarkup;

describe("kit", () => {
  it("does not submit a form unless asked to", () => {
    expect(html(<Button>x</Button>)).toContain('type="button"');
    expect(html(<Button type="submit">x</Button>)).toContain('type="submit"');
  });
  it("shows a spinner while busy and keeps the disabled state", () => {
    const busy = html(<Button busy disabled>x</Button>);
    expect(busy).toContain("animate-spin");
    expect(busy).toContain('disabled=""');
  });
  it("announces errors and only notes hints", () => {
    expect(html(<Notice>x</Notice>)).toContain('role="alert"');
    expect(html(<Notice tone="info" role="note">x</Notice>)).toContain('role="note"');
  });
  it("ties a field's label to its input", () => expect(html(<Field label="Name"><input /></Field>)).toMatch(/<label[^>]*>.*Name.*<input/));
  it("gives every table column a header cell", () => {
    const table = html(<DataTable columns={["A", "B"]}><tr><td>1</td><td>2</td></tr></DataTable>);
    expect(table.match(/<th scope="col"/g)).toHaveLength(2);
  });
  it("renders an empty state and a badge", () => {
    expect(html(<EmptyState>Nothing</EmptyState>)).toContain("Nothing");
    expect(html(<Badge tone="ok">ok</Badge>)).toContain("bg-ok-soft");
  });
});

describe("ticket facts", () => {
  it("writes status codes in plain words", () => {
    expect(label("RESOLVED_PENDING_CONFIRMATION")).toBe("resolved pending confirmation");
    expect(html(<StatusPill status="UNDER_REVIEW" />)).toContain("under review");
    expect(html(<StatusPill status="CLOSED" text="बंद" />)).toContain("बंद");
  });
  it("makes CRITICAL the only solid red priority", () => {
    expect(html(<PriorityChip priority="CRITICAL" />)).toContain("bg-danger ");
    for (const p of ["HIGH", "MEDIUM", "LOW"]) expect(html(<PriorityChip priority={p} />)).not.toContain("bg-danger ");
  });
  it("shows the lane, or nothing when there is none", () => {
    expect(html(<RouteChip route="human" />)).toContain("HUMAN");
    expect(html(<RouteChip route={null} />)).toBe("");
  });
  it("shows escalation next to risk", () => {
    expect(html(<RiskChip label="HIGH" level={2} />)).toContain("Escalated, level 2");
    expect(html(<RiskChip label={null} level={0} />)).toContain("Not checked yet");
  });
  it("shows confidence as a whole percentage, or says there is none", () => {
    expect(html(<ConfidenceMeter value={0.934} />)).toContain("93%");
    expect(html(<ConfidenceMeter value={null} />)).toContain("None");
  });
});

describe("file", () => {
  const desks = [{ name: "a", when: "Mon", stamp: <Stamp>IN</Stamp> }, { name: "b", stamp: <Stamp>ON</Stamp> }, { name: "c" }];
  it("marks exactly one current desk and says the file is there", () => {
    const list = html(<FileMovement desks={desks} current={1} here="File is here" />);
    expect(list.match(/aria-current="step"/g)).toHaveLength(1);
    expect(list.match(/File is here/g)).toHaveLength(1);
    expect(list).toContain('data-at="1"');
  });
  it("stamps and dates only the desks the file has left", () => {
    const list = html(<FileMovement desks={desks} current={1} here="x" />);
    expect(list.match(/data-testid="stamp"/g)).toHaveLength(1);
    expect(list).toContain("Mon");
  });
  it("marks no current desk once the file is closed", () => {
    const list = html(<FileMovement desks={desks} current={5} here="File is here" />);
    expect(list).not.toContain("aria-current");
    expect(list).not.toContain("File is here");
    expect(list).toContain('data-at="3"');
  });
  it("says a stamp in words", () => expect(html(<Stamp tone="danger" note="1 Jan">Not accepted</Stamp>)).toContain("Not accepted"));
});
