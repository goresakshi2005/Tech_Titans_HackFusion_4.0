import { ArrowRight, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import Recorder, { Dictation, voiceMode, type VoiceMode } from "../citizen/Recorder";
import TrackQr from "../citizen/TrackQr";
import { api } from "../shared/api";
import { LANGUAGES, strings, type Language } from "../shared/i18n";
import Listen from "../shared/speech";
import { Stamp } from "../ui/File";
import { Brand, FlagLine } from "../ui/Frame";
import { Button, Notice } from "../ui/kit";
import { useIntake } from "./useIntake";

export const IDLE_SECONDS = 60;

/** A shared machine in an office (docs/DECISIONS.md #136): large buttons, voice first, and nothing about the person
 * is kept here. Each complaint is filed by a new throwaway identity held in memory, and the screen clears itself
 * after the receipt or after a minute without a touch. */
export default function Kiosk() {
  const [language, setLanguage] = useState<Language | null>(null);
  const [round, setRound] = useState(0);
  if (!language)
    return (
      <Frame>
        <div className="m-auto w-full max-w-xl space-y-5" data-testid="kiosk-language">
          {LANGUAGES.map((l) => (
            <button key={l.code} lang={l.code} className="flex min-h-24 w-full items-center justify-between rounded-3xl border-2 border-line-strong bg-surface px-8 text-3xl font-semibold shadow-card transition-colors hover:border-brand hover:bg-brand-soft" onClick={() => setLanguage(l.code)}>
              {l.name}
              <ArrowRight className="size-8 text-faint" aria-hidden />
            </button>
          ))}
          <p className="pt-2 text-center text-muted">{LANGUAGES.map((l) => strings[l.code].kioskPrivacy).join(" · ")}</p>
          {LANGUAGES.map((l) => <p key={l.code} lang={l.code} className="text-center text-sm text-muted">{strings[l.code].consentNotice}</p>)}
        </div>
      </Frame>
    );
  const restart = () => {
    setLanguage(null);
    setRound((n) => n + 1);
  };
  return <Visit key={round} language={language} onEnd={restart} />;
}

function Frame({ children, onRestart, restartLabel }: { children: React.ReactNode; onRestart?: () => void; restartLabel?: string }) {
  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink" data-testid="kiosk">
      <FlagLine />
      <header className="flex flex-wrap items-center justify-between gap-3 bg-chrome px-6 py-4">
        <Brand />
        {onRestart && <Button data-testid="kiosk-restart" size="lg" onClick={onRestart}><RotateCcw className="size-5" aria-hidden />{restartLabel}</Button>}
      </header>
      <main className="flex flex-1 flex-col px-6 py-8">{children}</main>
    </div>
  );
}

/** Counts down while nobody touches the screen. Any touch or key starts it again; `paused` holds it. */
export function useIdle(seconds: number, paused: boolean, onIdle: () => void) {
  const [left, setLeft] = useState(seconds);
  const done = useRef(onIdle);
  done.current = onIdle;
  useEffect(() => {
    const again = () => setLeft(seconds);
    window.addEventListener("pointerdown", again);
    window.addEventListener("keydown", again);
    return () => {
      window.removeEventListener("pointerdown", again);
      window.removeEventListener("keydown", again);
    };
  }, [seconds]);
  useEffect(() => {
    if (paused) return setLeft(seconds);
    const timer = setInterval(() => setLeft((n) => n - 1), 1000);
    return () => clearInterval(timer);
  }, [paused, seconds]);
  useEffect(() => {
    if (left <= 0) done.current();
  }, [left]);
  return left;
}

function Visit({ language, onEnd }: { language: Language; onEnd: () => void }) {
  const t = strings[language];
  // In memory only: leaving this screen forgets who filed.
  const intake = useIntake(language, async () => (await api.createCitizen(language)).citizen_id);
  const [text, setText] = useState("");
  const [voice, setVoice] = useState<VoiceMode>(null);
  const [blocked, setBlocked] = useState(false);
  const [receipt, setReceipt] = useState<{ ticketId: string; citizenId: string } | null>(null);
  const left = useIdle(IDLE_SECONDS, intake.busy !== null, onEnd);

  useEffect(() => {
    api.health().then((h) => setVoice(voiceMode(h.stt)), () => {});
  }, []);
  useEffect(() => {
    if (intake.heard !== null) setText(intake.heard);
  }, [intake.heard]);

  const { reply, busy } = intake;
  const ready = reply && !reply.needs_clarification;
  const [fixing, setFixing] = useState(false);

  async function send() {
    const message = text.trim();
    if (!message) return;
    if (await intake.say(message)) {
      setText("");
      setFixing(false);
    }
  }
  async function submit() {
    const ticket = await intake.confirm();
    if (ticket) setReceipt({ ticketId: ticket.ticket_id, citizenId: ticket.citizenId });
  }

  if (receipt)
    return (
      <Frame>
        <section className="m-auto w-full max-w-2xl space-y-6 text-center" data-testid="kiosk-receipt" lang={language}>
          <h1 className="text-3xl font-semibold">{t.createdTitle}</h1>
          <div className="relative border border-paper-line bg-paper px-6 py-8">
            <span className="absolute right-4 top-4"><Stamp size="lg" tone="ok" tilt={-8}>{t.stamp_SUBMITTED}</Stamp></span>
            <p className="text-lg text-muted">{t.createdNumber}</p>
            <p data-testid="kiosk-ticket" className="mt-2 font-mono text-5xl font-bold tracking-wider text-brand-text sm:text-6xl">{receipt.ticketId}</p>
            <div className="mt-6 flex justify-center border-t-2 border-dashed border-paper-line pt-6"><TrackQr ticketId={receipt.ticketId} t={t} size={176} note={t.kioskReceipt} handover={receipt.citizenId} /></div>
          </div>
          <Button data-testid="kiosk-done" variant="accent" size="lg" className="!min-h-16 !px-10 !text-xl" onClick={onEnd}>{t.kioskDone}</Button>
          <p className="text-muted" data-testid="kiosk-countdown">{t.kioskReset.replace("{n}", String(Math.max(left, 0)))}</p>
        </section>
      </Frame>
    );

  const prompt = ready && !fixing ? reply.draft.confirmation_summary : reply?.clarifying_question ?? null;
  return (
    <Frame onRestart={onEnd} restartLabel={t.kioskRestart}>
      <div className="m-auto w-full max-w-2xl space-y-6" lang={language} data-testid="kiosk-visit">
        <h1 className="text-3xl font-semibold">{ready && !fixing ? t.kioskCheck : t.kioskTitle}</h1>
        {prompt && (
          <div className="space-y-3 rounded-3xl border border-t-4 border-line border-t-brand bg-surface p-6 shadow-card" aria-live="polite">
            <p className="whitespace-pre-wrap break-words text-2xl leading-snug" data-testid="kiosk-prompt">{prompt}</p>
            <Listen text={prompt} language={language} t={t} size="lg" />
          </div>
        )}
        {ready && !fixing ? (
          <div className="grid gap-4 sm:grid-cols-2">
            <Button data-testid="kiosk-submit" variant="accent" size="lg" className="!min-h-24 !text-2xl" busy={busy === "confirm"} disabled={busy !== null} onClick={() => void submit()}>{busy === "confirm" ? t.submitting : t.kioskSubmit}</Button>
            <Button data-testid="kiosk-fix" size="lg" className="!min-h-24 !text-2xl" disabled={busy !== null} onClick={() => setFixing(true)}>{t.kioskFix}</Button>
          </div>
        ) : (
          <>
            {voice === "server" && <Recorder large label={t.kioskSpeak} t={t} disabled={busy !== null} onRecording={(r) => void intake.sayRecording(r)} onBlocked={() => setBlocked(true)} />}
            {voice === "browser" && (
              <>
                <Dictation large label={t.kioskSpeak} t={t} language={language} disabled={busy !== null} onHeard={intake.heardInBrowser}
                  onProblem={(kind) => (kind === "blocked" ? setBlocked(true) : intake.problem(kind === "unclear" ? "voiceUnclear" : "voiceFailed"))} />
                <p className="text-sm text-muted" data-testid="browser-voice-note">{t.browserVoiceNote}</p>
              </>
            )}
            {intake.heard !== null && <Notice tone="warn" role="status">{t.heardRight}</Notice>}
            <label className="block text-lg font-medium">
              {t.kioskOrType}
              <textarea data-testid="kiosk-text" className="mt-2 w-full rounded-2xl border-2 border-line-strong bg-surface p-4 text-xl outline-none focus:border-brand" rows={3} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} />
            </label>
            <Button data-testid="kiosk-next" variant="accent" size="lg" block className="!min-h-20 !text-2xl" busy={busy === "message"} disabled={busy !== null || !text.trim()} onClick={() => void send()}>
              {busy === "message" ? t.thinking : busy === "voice" ? t.listening : t.kioskNext} <ArrowRight className="size-6" aria-hidden />
            </Button>
          </>
        )}
        {blocked && <Notice>{t.micBlocked}</Notice>}
        {intake.error && <Notice>{t[intake.error]}</Notice>}
        <p className="text-center text-muted">{t.kioskPrivacy} {left <= 20 && <span data-testid="kiosk-idle">{t.kioskReset.replace("{n}", String(Math.max(left, 0)))}</span>}</p>
      </div>
    </Frame>
  );
}
