import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../shared/api";
import { canRetry, messageIds, pending, retryDelay, type Pending } from "./pending";

const SAVED: Pending = {
  citizenId: "citizen-1",
  sessionId: "session-1",
  edits: { category_guess: "Roads", taluka: "Nanded", locality: "Vazirabad", urgency: "high", language: "en" },
  location: null,
  savedAt: "2026-12-30T10:00:00.000Z",
};

describe("a submission kept for a poor connection", () => {
  beforeEach(() => {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("is retried when the request never arrived or the server was unreachable, not when the server said no", () => {
    expect(canRetry(new TypeError("Failed to fetch"))).toBe(true);
    for (const status of [408, 429, 502, 503, 504]) expect(canRetry(new ApiError(status, "x"))).toBe(true);
    for (const status of [400, 401, 404, 409, 422, 500]) expect(canRetry(new ApiError(status, "x"))).toBe(false);
  });

  it("waits a little longer each time, never more than a minute", () => {
    expect([1, 2, 3, 4, 5, 9].map(retryDelay)).toEqual([5, 10, 20, 40, 60, 60]);
  });

  it("survives a closed page and belongs only to the citizen who made it", () => {
    expect(pending.load("citizen-1")).toBeNull();
    pending.save(SAVED);
    expect(pending.load("citizen-1")).toEqual(SAVED);
    expect(pending.load("citizen-2")).toBeNull();
    expect(pending.load(null)).toBeNull();
    pending.clear();
    expect(pending.load("citizen-1")).toBeNull();
  });

  it("ignores something unreadable in storage, and storage that is blocked", () => {
    localStorage.setItem("nivaran.pending_submission", "{not json");
    expect(pending.load("citizen-1")).toBeNull();
    localStorage.setItem("nivaran.pending_submission", JSON.stringify({ citizenId: "citizen-1" }));
    expect(pending.load("citizen-1")).toBeNull();
    vi.stubGlobal("localStorage", { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); }, removeItem: () => { throw new Error("blocked"); } });
    expect(() => { pending.save(SAVED); pending.clear(); }).not.toThrow();
    expect(pending.load("citizen-1")).toBeNull();
  });

  it("gives the same id to the same message sent again, and a new one to new words", () => {
    const ids = messageIds();
    const first = ids.for("pothole near the school");
    expect(first.length).toBeGreaterThanOrEqual(8);
    expect(first.length).toBeLessThanOrEqual(64);
    expect(ids.for("pothole near the school")).toBe(first); // the retry
    expect(ids.for("pothole near the temple")).not.toBe(first);
    ids.done();
    expect(ids.for("pothole near the temple")).not.toBe(ids.for("pothole near the school"));
  });
});
