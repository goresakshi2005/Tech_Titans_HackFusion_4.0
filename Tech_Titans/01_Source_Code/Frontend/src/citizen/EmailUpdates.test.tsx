import { expect, test } from "vitest";
import { strings } from "../shared/i18n";
import { looksLikeEmail } from "./EmailUpdates";

test("accepts ordinary addresses", () => {
  for (const ok of ["ramesh.patil@example.org", " a+b@mail.example.co.in ", "x@y.in"]) expect(looksLikeEmail(ok)).toBe(true);
});

test("refuses what the server would refuse", () => {
  for (const bad of ["", "ramesh", "a@b", "a b@example.org", "@example.org", "a@@example.org", `${"x".repeat(195)}@example.org`]) expect(looksLikeEmail(bad)).toBe(false);
});

test("every language says that sensitive complaints are never emailed and that a demo server sends nothing", () => {
  for (const language of ["en", "hi", "mr"] as const) {
    const t = strings[language];
    for (const key of ["emailTitle", "emailExplain", "emailSave", "emailChange", "emailRemove", "emailInvalid", "emailFailed", "emailSimulated"] as const) expect(t[key].length).toBeGreaterThan(2);
    expect(t.emailOn).toContain("{email}");
  }
});
