import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { strings } from "../shared/i18n";
import { TextSizeSwitch } from "./kit";
import { applyTextSize, currentTextSize, saveTextSize } from "./theme";

let store: Record<string, string>;
let root: { dataset: Record<string, string> };
beforeEach(() => {
  store = {};
  root = { dataset: {} };
  vi.stubGlobal("localStorage", { getItem: (k: string) => store[k] ?? null, setItem: (k: string, v: string) => { store[k] = v; } });
  vi.stubGlobal("document", { documentElement: root });
});
afterEach(() => vi.unstubAllGlobals());

test("normal until chosen, then remembered and put on the page", () => {
  expect(currentTextSize()).toBe("normal");
  saveTextSize("large");
  expect(store["nivaran.text"]).toBe("large");
  expect(root.dataset.text).toBe("large");
  expect(currentTextSize()).toBe("large");
  saveTextSize("normal");
  expect(root.dataset.text).toBeUndefined();
  expect(currentTextSize()).toBe("normal");
});

test("a saved choice is applied when the page starts", () => {
  store["nivaran.text"] = "large";
  applyTextSize();
  expect(root.dataset.text).toBe("large");
});

test("blocked storage never breaks the page", () => {
  vi.stubGlobal("localStorage", { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } });
  expect(currentTextSize()).toBe("normal");
  saveTextSize("large");
  expect(root.dataset.text).toBe("large"); // still works for this visit
});

test("the switch says what it does and whether it is on", () => {
  const off = renderToStaticMarkup(<TextSizeSwitch label={strings.mr.textSize} />);
  expect(off).toContain(`aria-label="${strings.mr.textSize}"`);
  expect(off).toContain('aria-pressed="false"');
  expect(off).toContain("A+");
  store["nivaran.text"] = "large";
  const on = renderToStaticMarkup(<TextSizeSwitch label={strings.mr.textSize} />);
  expect(on).toContain('aria-pressed="true"');
});
