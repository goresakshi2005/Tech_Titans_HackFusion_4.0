// Reading replies aloud with the browser's own voices (docs/DECISIONS.md #134). Nothing is sent anywhere:
// the button is shown only when this browser has a voice for the language and the server has not switched it off.
import { Square, Volume2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "./api";
import type { Language, Strings } from "./i18n";

const synth = () => (typeof window !== "undefined" && "speechSynthesis" in window ? window.speechSynthesis : null);

let allowed: Promise<boolean> | null = null;
const serverAllows = () => (allowed ??= api.health().then((h) => h.tts === "browser", () => false));

/** A voice for the language, an Indian one first. Null when the browser has none. */
export function voiceFor(language: Language, voices: Pick<SpeechSynthesisVoice, "lang">[]): number {
  const codes = voices.map((v) => v.lang.toLowerCase().replace("_", "-"));
  const indian = codes.indexOf(`${language}-in`);
  return indian >= 0 ? indian : codes.findIndex((c) => c === language || c.startsWith(`${language}-`));
}

export function useVoice(language: Language): SpeechSynthesisVoice | null {
  const [voice, setVoice] = useState<SpeechSynthesisVoice | null>(null);
  useEffect(() => {
    const s = synth();
    if (!s) return;
    let live = true;
    const pick = () =>
      void serverAllows().then((ok) => {
        const voices = s.getVoices();
        if (live) setVoice(ok ? voices[voiceFor(language, voices)] ?? null : null);
      });
    pick();
    s.addEventListener?.("voiceschanged", pick); // most browsers load their voices a moment after the page
    return () => {
      live = false;
      s.removeEventListener?.("voiceschanged", pick);
    };
  }, [language]);
  return voice;
}

export function speak(text: string, voice: SpeechSynthesisVoice, onEnd: () => void) {
  const s = synth();
  if (!s) return onEnd();
  const words = new SpeechSynthesisUtterance(text);
  words.voice = voice;
  words.lang = voice.lang;
  words.onend = words.onerror = onEnd;
  s.cancel();
  s.speak(words);
}

type Props = { text: string; language: Language; t: Strings; size?: "sm" | "lg"; className?: string };

/** Renders nothing when the text cannot be read aloud here. */
export default function Listen({ text, language, t, size = "sm", className = "" }: Props) {
  const voice = useVoice(language);
  const [speaking, setSpeaking] = useState(false);
  useEffect(() => () => synth()?.cancel(), []);
  if (!voice || !text.trim()) return null;
  const Icon = speaking ? Square : Volume2;
  return (
    <button
      type="button"
      data-testid="listen"
      aria-pressed={speaking}
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-line-strong bg-surface font-medium text-brand-text transition-colors hover:bg-brand-soft ${size === "lg" ? "min-h-14 px-5 text-lg" : "min-h-8 px-2.5 text-xs"} ${className}`}
      onClick={() => {
        if (speaking) {
          synth()?.cancel();
          setSpeaking(false);
        } else {
          setSpeaking(true);
          speak(text, voice, () => setSpeaking(false));
        }
      }}
    >
      <Icon className={size === "lg" ? "size-5" : "size-3.5"} aria-hidden />
      {speaking ? t.stopListening : t.listen}
    </button>
  );
}
