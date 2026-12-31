import { Brand, FlagLine, Masthead } from "../ui/Frame";
import { ChevronLeft, Mic, SendHorizontal } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import Recorder, { canRecord } from "../citizen/Recorder";
import { storage } from "../citizen/storage";
import { api, ApiError } from "../shared/api";
import { LANGUAGES, strings, type Language, type Strings } from "../shared/i18n";
import { Button, Field, INPUT, Notice } from "../ui/kit";
import { useIntake } from "./useIntake";

type Message = { key: string; from: "me" | "service"; text: string; ts: string; voice?: boolean; choices?: boolean };

const PHONE = /^\+?\d{10,13}$/;
const POLL_MS = 4000;

/** What a WhatsApp channel would look like (docs/DECISIONS.md #135). It is this app talking to its own intake
 * endpoints: no message leaves the system. Updates the system records for the channel `whatsapp_simulated`
 * arrive here as incoming messages. */
export default function WhatsApp() {
  const [language, setLanguage] = useState<Language>(storage.language() ?? "mr");
  const [citizenId, setCitizenId] = useState<string | null>(storage.whatsappId());
  const t = strings[language];
  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink" lang={language}>
      <FlagLine />
      <Masthead brand={<Link to="/citizen" aria-label={t.back}><Brand subtitle={t.govSubtitle} small /></Link>} />
      <div className="flex flex-1 flex-col items-center gap-4 px-3 py-5">
      <div className="flex w-full max-w-sm items-center justify-between gap-3 text-sm">
        <Link className="inline-flex items-center gap-1 text-brand-text underline underline-offset-2" to="/citizen"><ChevronLeft className="size-4" aria-hidden />{t.back}</Link>
        <select aria-label={t.changeLanguage} className="rounded-lg border border-line-strong bg-surface px-2 py-1.5" value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
          {LANGUAGES.map((l) => <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>)}
        </select>
      </div>
      <Notice tone="info" role="note" className="w-full max-w-sm" data-testid="wa-note">{t.waNote}</Notice>
      <div className="flex h-[42rem] max-h-[calc(100vh-11rem)] w-full max-w-sm flex-col overflow-hidden rounded-[2.25rem] border-8 border-ink/85 bg-raised shadow-card" data-testid="wa-phone">
        <header className="flex items-center gap-3 bg-brand px-4 py-3 text-on-brand">
          <span className="grid size-9 place-items-center rounded-full bg-on-brand/20 font-semibold" aria-hidden>N</span>
          <span className="min-w-0 leading-tight">
            <span className="block font-semibold">Nivaran AI</span>
            <span className="block text-xs opacity-85" data-testid="wa-label">{t.waTitle}</span>
          </span>
        </header>
        {citizenId ? (
          <Thread key={`${citizenId}:${language}`} {...{ citizenId, language, t }} onForgotten={() => { storage.setWhatsappId(null); setCitizenId(null); }} />
        ) : (
          <Join language={language} t={t} onJoined={(id) => { storage.setWhatsappId(id); setCitizenId(id); }} />
        )}
      </div>
      </div>
    </div>
  );
}

/** A WhatsApp chat starts from a phone number, so the simulation asks for one. It is sent to the server once and not kept in the browser. */
function Join({ language, t, onJoined }: { language: Language; t: Strings; onJoined: (citizenId: string) => void }) {
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const number = phone.replace(/[\s-]/g, "");
  async function join(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFailed(null);
    try {
      onJoined((await api.createCitizen(language, number)).citizen_id);
    } catch (err) {
      setFailed(err instanceof ApiError && err.status === 429 ? t.tooMany : t.errorNetwork);
      setBusy(false);
    }
  }
  return (
    <form className="m-auto w-full space-y-3 bg-surface p-5" onSubmit={(e) => void join(e)} data-testid="wa-join">
      <Field label={t.waPhone}>
        <input data-testid="wa-phone-number" className={INPUT} inputMode="tel" autoComplete="off" maxLength={16} value={phone} onChange={(e) => setPhone(e.target.value)} />
      </Field>
      <p className="text-xs text-muted">{t.waPhoneHint}</p>
      <p className="text-xs text-muted">{t.consentNotice}</p>
      <Button data-testid="wa-start" type="submit" variant="accent" block busy={busy} disabled={busy || !PHONE.test(number)}>{t.waStart}</Button>
      {failed && <Notice>{failed}</Notice>}
    </form>
  );
}

type ThreadProps = { citizenId: string; language: Language; t: Strings; onForgotten: () => void };

function Thread({ citizenId, language, t, onForgotten }: ThreadProps) {
  const intake = useIntake(language, async () => citizenId);
  const [sent, setSent] = useState<Message[]>([]);
  const [updates, setUpdates] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [voice, setVoice] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const count = useRef(0);
  const add = (m: Omit<Message, "key" | "ts">) => setSent((all) => [...all, { ...m, key: `local:${count.current++}`, ts: new Date().toISOString() }]);

  useEffect(() => {
    api.health().then((h) => setVoice(h.stt === "ok" && canRecord()), () => {});
  }, []);

  // Updates recorded for this number, for its most recent complaints.
  useEffect(() => {
    let live = true;
    async function load() {
      try {
        const tickets = (await api.complaints(citizenId)).slice(0, 3);
        const details = await Promise.all(tickets.map((c) => api.complaint(citizenId, c.ticket_id)));
        if (!live) return;
        setUpdates(details.flatMap((d) => d.notifications
          .filter((n) => n.channel === "whatsapp_simulated")
          .map((n, i) => ({ key: `${d.ticket_id}:${i}`, from: "service" as const, text: n.message, ts: n.ts }))));
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) onForgotten(); // the database was reset: ask for the number again
      }
    }
    void load();
    const timer = setInterval(() => void load(), POLL_MS);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [citizenId, onForgotten]);

  const messages = [...sent, ...updates].sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts)); // server times carry their own offset
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, intake.busy]);
  useEffect(() => {
    if (intake.heard !== null) setText(intake.heard);
  }, [intake.heard]);

  const { reply, busy } = intake;
  const answer = (r: { clarifying_question: string | null; needs_clarification: boolean; draft: { confirmation_summary: string } }) =>
    add({ from: "service", text: r.clarifying_question ?? r.draft.confirmation_summary, choices: !r.needs_clarification });

  async function send(e: FormEvent) {
    e.preventDefault();
    const message = text.trim();
    if (!message || busy) return;
    add({ from: "me", text: message });
    setText("");
    const r = await intake.say(message);
    if (r) answer(r);
  }
  async function sendVoice(recording: Blob) {
    const r = await intake.sayRecording(recording);
    if (!r || r.needs_transcript_check) return; // an unsure transcript goes into the box to be checked first
    add({ from: "me", text: r.transcript, voice: true });
    answer(r);
  }
  async function submit() {
    const ticket = await intake.confirm();
    if (!ticket) return;
    add({ from: "me", text: t.waSubmit });
    add({ from: "service", text: t.waCreated.replace("{id}", ticket.ticket_id) });
    intake.reset();
  }

  const lastChoice = [...sent].reverse().find((m) => m.from === "service")?.key;
  const time = (ts: string) => new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return (
    <>
      <div className="flex-1 space-y-2 overflow-y-auto px-3 py-3" aria-live="polite" data-testid="wa-thread">
        <Bubble from="service" text={t.greeting} />
        {messages.map((m) => (
          <div key={m.key}>
            <Bubble from={m.from} text={m.text} time={time(m.ts)} voice={m.voice ? t.waVoiceNote : undefined} incoming={m.key.includes(":") && !m.key.startsWith("local:")} />
            {m.choices && m.key === lastChoice && reply && !reply.needs_clarification && (
              <div className="mt-1.5 grid max-w-[85%] grid-cols-2 gap-1.5">
                <Button data-testid="wa-submit" variant="accent" size="sm" busy={busy === "confirm"} disabled={busy !== null} onClick={() => void submit()}>{t.waSubmit}</Button>
                <Button data-testid="wa-change" size="sm" disabled={busy !== null} onClick={() => add({ from: "service", text: t.waChangeHint })}>{t.waChange}</Button>
              </div>
            )}
          </div>
        ))}
        {(busy === "message" || busy === "voice") && <Bubble from="service" text={busy === "voice" ? t.listening : t.thinking} />}
        {intake.heard !== null && !busy && <Notice tone="warn" role="status">{t.heardRight}</Notice>}
        {blocked && <Notice>{t.micBlocked}</Notice>}
        {intake.error && <Notice>{t[intake.error]}</Notice>}
        <div ref={end} />
      </div>
      <form onSubmit={(e) => void send(e)} className="flex items-end gap-2 border-t border-line bg-surface p-2">
        <textarea data-testid="wa-text" aria-label={t.placeholder} className="min-h-11 flex-1 resize-none rounded-2xl border border-line-strong bg-canvas px-3 py-2 text-sm outline-none focus:border-brand" rows={1} maxLength={4000} placeholder={t.placeholder} value={text} onChange={(e) => setText(e.target.value)} />
        {voice && <Recorder t={t} disabled={busy !== null} onRecording={(r) => void sendVoice(r)} onBlocked={() => setBlocked(true)} />}
        <Button data-testid="wa-send" type="submit" variant="accent" aria-label={t.send} className="!min-h-11 !rounded-full" disabled={busy !== null || !text.trim()}><SendHorizontal className="size-4" aria-hidden /></Button>
      </form>
    </>
  );
}

function Bubble({ from, text, time, voice, incoming }: { from: "me" | "service"; text: string; time?: string; voice?: string; incoming?: boolean }) {
  const mine = from === "me";
  return (
    <div className={`flex ${mine ? "justify-end" : "justify-start"}`} data-testid={incoming ? "wa-update" : undefined}>
      <p className={`max-w-[85%] whitespace-pre-wrap break-words rounded-2xl px-3 py-2 text-sm shadow-card ${mine ? "rounded-tr-sm bg-brand-soft text-ink" : "rounded-tl-sm bg-surface text-ink"}`}>
        {voice && <span className="mb-1 flex items-center gap-1 text-xs text-muted"><Mic className="size-3.5" aria-hidden />{voice}</span>}
        {text}
        {time && <span className="mt-0.5 block text-right text-[0.6875rem] text-faint">{time}</span>}
      </p>
    </div>
  );
}
