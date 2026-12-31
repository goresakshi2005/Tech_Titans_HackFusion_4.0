import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { Question } from "../shared/api";
import { strings } from "../shared/i18n";
import Questions, { typed } from "./Questions";

const q = (over: Partial<Question>): Question => ({ field_id: "landmark", prompt: "Nearest public landmark", type: "text", choices: [], min: null, max: null, problem: "missing", ...over });

test("an answer is sent in the type the policy asks for", () => {
  expect(typed(q({}), "  Bus stand ")).toBe("Bus stand");
  expect(typed(q({}), "   ")).toBeNull();
  expect(typed(q({ type: "integer" }), "12")).toBe(12);
  expect(typed(q({ type: "integer" }), "1.5")).toBeNull();
  expect(typed(q({ type: "boolean" }), "false")).toBe(false);
  expect(typed(q({ type: "boolean" }), "")).toBeNull();
  expect(typed(q({ type: "enum", choices: ["street", "area"] }), "area")).toBe("area");
});

test("only the open questions are asked, each in its own kind of field, in the citizen's language", () => {
  const html = renderToStaticMarkup(
    <Questions citizenId="c" ticketId="NVR-000001" t={strings.hi} onSaved={() => {}} questions={[
      q({}), q({ field_id: "affected_sites", prompt: "How many sites are affected?", type: "integer", min: 1, max: 100 }),
      q({ field_id: "impact", prompt: "How widespread is the issue?", type: "enum", choices: ["single", "street"] }),
    ]} />,
  );
  expect(html).toContain("Nearest public landmark");
  expect(html).toContain('type="number"');
  expect(html).toContain('max="100"');
  expect(html).toContain("<option value=\"street\">street</option>");
  expect(html).toContain(strings.hi.moreDetailsTitle);
  expect(html).toContain("1 से 100");
});
