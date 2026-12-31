import { Mic, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Language, Strings } from "../shared/i18n";

const MAX_SECONDS = 30;
const TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"]; // Safari records mp4

export const canRecord = () => typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

/** The part of the browser's own speech recognition that is used here. Chrome and Edge name it with a prefix. */
export type Recognition = {
  lang: string; continuous: boolean; interimResults: boolean;
  start: () => void; stop: () => void; abort: () => void;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
};
const recognitionClass = (): (new () => Recognition) | undefined => {
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
};
export const canDictate = () => typeof window !== "undefined" && !!recognitionClass();

/** "server": the recording goes to this system's own speech-to-text. "browser": the server has none, so the
 *  browser's recognition is used and the person always checks the text (docs/DECISIONS.md #165). */
export type VoiceMode = "server" | "browser" | null;
export const voiceMode = (stt: string): VoiceMode => (stt === "ok" && canRecord() ? "server" : canDictate() ? "browser" : null);

const SPOKEN: Record<Language, string> = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" };

type Props = { t: Strings; disabled: boolean; onRecording: (recording: Blob) => void; onBlocked: () => void; large?: boolean; label?: string };

/** Press to speak, press again to stop. Stops by itself after 30 seconds (spec 12.1). */
export default function Recorder({ t, disabled, onRecording, onBlocked, large, label }: Props) {
  const [left, setLeft] = useState<number | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const starting = useRef(false);
  const gone = useRef(false);

  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true; // leaving the page throws the recording away and frees the microphone
      recorder.current?.stop();
    };
  }, []);

  const recording = left !== null;
  useEffect(() => {
    if (!recording) return;
    const timer = setInterval(() => setLeft((n) => (n === null ? n : n - 1)), 1000);
    return () => clearInterval(timer);
  }, [recording]);
  useEffect(() => {
    if (left !== null && left <= 0) recorder.current?.stop();
  }, [left]);

  async function start() {
    if (starting.current) return;
    starting.current = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (gone.current) return stream.getTracks().forEach((track) => track.stop());
      const r = new MediaRecorder(stream, { mimeType: TYPES.find((type) => MediaRecorder.isTypeSupported(type)) });
      const parts: Blob[] = [];
      r.ondataavailable = (e) => parts.push(e.data);
      r.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        recorder.current = null;
        if (gone.current) return;
        setLeft(null);
        onRecording(new Blob(parts, { type: r.mimeType }));
      };
      recorder.current = r;
      r.start();
      setLeft(MAX_SECONDS);
    } catch {
      onBlocked();
    } finally {
      starting.current = false;
    }
  }

  return <MicButton t={t} disabled={disabled} large={large} label={label} left={left} onClick={() => (recording ? recorder.current?.stop() : void start())} />;
}

type ButtonProps = { t: Strings; disabled: boolean; large?: boolean; label?: string; left: number | null; onClick: () => void };

function MicButton({ t, disabled, large, label, left, onClick }: ButtonProps) {
  const recording = left !== null;
  return (
    <button
      type="button"
      data-testid="record"
      aria-pressed={recording}
      aria-label={recording ? t.stop : t.record}
      title={recording ? t.stop : t.record}
      disabled={disabled}
      onClick={onClick}
      className={`relative inline-flex shrink-0 items-center font-medium ${large ? "min-h-28 w-full justify-center gap-4 rounded-3xl px-6 text-2xl" : "min-h-11 gap-2 rounded-xl px-3 text-sm"} transition-colors disabled:opacity-50 ${
        recording ? "bg-danger text-white" : "border border-line-strong bg-surface text-brand-text hover:bg-brand-soft"
      }`}
    >
      {recording && <span className={`absolute inset-0 animate-ping bg-danger opacity-30 ${large ? "rounded-3xl" : "rounded-xl"}`} aria-hidden />}
      {recording ? <Square className={`relative fill-current ${large ? "size-8" : "size-4"}`} aria-hidden /> : <Mic className={large ? "size-10" : "size-5"} aria-hidden />}
      <span className="relative">
        {recording ? t.stop : large ? (label ?? t.record) : <span className="hidden sm:inline">{t.record}</span>}
        {recording && <span className="block text-xs font-normal tabular-nums">{t.secondsLeft.replace("{n}", String(left))}</span>}
      </span>
    </button>
  );
}

type Problem = "blocked" | "unclear" | "failed";

/** Starts the browser's recognition and reports once, when it ends: the text it heard, or why there is none. */
export function dictate(Class: new () => Recognition, lang: string, onHeard: (text: string) => void, onProblem: (kind: Problem) => void): Recognition | null {
  const r = new Class();
  const heard: string[] = [];
  let problem: Problem | null = null;
  r.lang = lang;
  r.continuous = true; // a pause does not end it: the person presses stop
  r.interimResults = false;
  r.onresult = (e) => {
    for (let i = e.resultIndex; i < e.results.length; i++) if (e.results[i].isFinal) heard.push(e.results[i][0].transcript.trim());
  };
  r.onerror = (e) => {
    if (e.error === "not-allowed" || e.error === "service-not-allowed") problem = "blocked";
    else if (e.error !== "no-speech" && e.error !== "aborted") problem = "failed"; // "network": the browser's service is unreachable
  };
  r.onend = () => {
    const text = heard.filter(Boolean).join(" ");
    if (text) onHeard(text);
    else onProblem(problem ?? "unclear");
  };
  try {
    r.start();
    return r;
  } catch {
    onProblem("failed");
    return null;
  }
}

type DictationProps = {
  t: Strings; language: Language; disabled: boolean; large?: boolean; label?: string;
  onHeard: (text: string) => void;
  onProblem: (kind: Problem) => void;
};

/** The same button, for when the server has no speech-to-text: the browser listens and hands back text. No audio
 *  reaches this system. The same 30-second limit applies. */
export function Dictation({ t, language, disabled, large, label, onHeard, onProblem }: DictationProps) {
  const [left, setLeft] = useState<number | null>(null);
  const recognition = useRef<Recognition | null>(null);

  useEffect(() => () => recognition.current?.abort(), []); // leaving the page throws away what was heard

  const listening = left !== null;
  useEffect(() => {
    if (!listening) return;
    const timer = setInterval(() => setLeft((n) => (n === null ? n : n - 1)), 1000);
    return () => clearInterval(timer);
  }, [listening]);
  useEffect(() => {
    if (left !== null && left <= 0) recognition.current?.stop();
  }, [left]);

  function start() {
    const Class = recognitionClass();
    if (!Class || recognition.current) return;
    const done = () => {
      recognition.current = null;
      setLeft(null);
    };
    recognition.current = dictate(Class, SPOKEN[language], (text) => (done(), onHeard(text)), (kind) => (done(), onProblem(kind)));
    if (recognition.current) setLeft(MAX_SECONDS);
  }

  return <MicButton t={t} disabled={disabled} large={large} label={label} left={left} onClick={() => (listening ? recognition.current?.stop() : start())} />;
}
