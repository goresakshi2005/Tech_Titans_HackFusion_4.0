import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, test, vi } from "vitest";
import { strings } from "../shared/i18n";
import { Dictation, dictate, voiceMode, type Recognition } from "./Recorder";

afterEach(() => vi.unstubAllGlobals());

class Fake {
  static last: Fake;
  lang = ""; continuous = false; interimResults = true; started = false;
  onresult: Recognition["onresult"] = null; onerror: Recognition["onerror"] = null; onend: Recognition["onend"] = null;
  constructor() { Fake.last = this; }
  start() { this.started = true; }
  stop() { this.onend?.(); }
  abort() {}
  say(...parts: [string, boolean][]) {
    this.onresult?.({ resultIndex: 0, results: parts.map(([transcript, isFinal]) => Object.assign([{ transcript }], { isFinal })) });
  }
}
const recorder = () => vi.stubGlobal("MediaRecorder", class {});
const microphone = () => vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: () => {} } });

test("the server's own speech-to-text is used when it is there", () => {
  recorder(); microphone();
  vi.stubGlobal("window", { webkitSpeechRecognition: Fake });
  expect(voiceMode("ok")).toBe("server");
});

test("without it, the browser's recognition is the fallback", () => {
  recorder(); microphone();
  vi.stubGlobal("window", { webkitSpeechRecognition: Fake });
  expect(voiceMode("disabled")).toBe("browser");
  expect(voiceMode("error")).toBe("browser");
  vi.stubGlobal("window", { SpeechRecognition: Fake });
  expect(voiceMode("disabled")).toBe("browser");
});

test("no voice at all where the browser cannot listen either", () => {
  vi.stubGlobal("window", {});
  expect(voiceMode("disabled")).toBeNull();
});

test("what was heard is handed back once, when listening ends, in the chosen language", () => {
  const heard: string[] = [], problems: string[] = [];
  const r = dictate(Fake as never, "mr-IN", (t) => heard.push(t), (p) => problems.push(p));
  expect(Fake.last.started && Fake.last.lang === "mr-IN" && Fake.last.continuous && !Fake.last.interimResults).toBe(true);
  Fake.last.say([" रस्त्यावर खड्डे आहेत ", true], ["not final", false], ["उमरी", true]);
  expect(heard).toEqual([]);
  r?.stop();
  expect(heard).toEqual(["रस्त्यावर खड्डे आहेत उमरी"]);
  expect(problems).toEqual([]);
});

test.each([["not-allowed", "blocked"], ["service-not-allowed", "blocked"], ["network", "failed"], ["no-speech", "unclear"]])(
  "error %s with nothing heard is reported as %s", (error, kind) => {
    const problems: string[] = [];
    dictate(Fake as never, "en-IN", () => {}, (p) => problems.push(p));
    Fake.last.onerror?.({ error });
    Fake.last.onend?.();
    expect(problems).toEqual([kind]);
  });

test("silence is unclear, and text heard before an error is still kept", () => {
  const heard: string[] = [], problems: string[] = [];
  dictate(Fake as never, "en-IN", (t) => heard.push(t), (p) => problems.push(p));
  Fake.last.onend?.();
  expect(problems).toEqual(["unclear"]);
  dictate(Fake as never, "en-IN", (t) => heard.push(t), (p) => problems.push(p));
  Fake.last.say(["no water in Loha", true]);
  Fake.last.onerror?.({ error: "network" });
  Fake.last.onend?.();
  expect(heard).toEqual(["no water in Loha"]);
});

test("a browser that refuses to start is a failure, not a crash", () => {
  const problems: string[] = [];
  class Broken extends Fake { start() { throw new Error("already started"); } }
  expect(dictate(Broken as never, "en-IN", () => {}, (p) => problems.push(p))).toBeNull();
  expect(problems).toEqual(["failed"]);
});

test("the button looks and reads like the recording button", () => {
  const html = renderToStaticMarkup(<Dictation t={strings.hi} language="hi" disabled={false} onHeard={() => {}} onProblem={() => {}} />);
  expect(html).toContain('data-testid="record"');
  expect(html).toContain(strings.hi.record);
});

test("the note about the browser exists in every language", () => {
  for (const language of ["en", "hi", "mr"] as const) expect(strings[language].browserVoiceNote.length).toBeGreaterThan(40);
});
