import { Bot, SendHorizontal } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, type DraftEdits, type GpsPhoto, type Location, type MessageReply, type Unfinished } from "../shared/api";
import type { Language, Strings } from "../shared/i18n";
import Listen from "../shared/speech";
import { Button, Notice } from "../ui/kit";
import DraftCard from "./DraftCard";
import { canRetry, messageIds, pending, retryDelay, type Pending } from "./pending";
import Recorder, { Dictation, voiceMode, type VoiceMode } from "./Recorder";
import { storage } from "./storage";

type Bubble = { from: "citizen" | "assistant"; text: string };
type Session = { citizenId: string; sessionId: string; talukas: string[] };

async function openSession(language: Language): Promise<Session> {
  const start = async (citizenId: string) => {
    const s = await api.createSession(citizenId, language);
    return { citizenId, sessionId: s.session_id, talukas: s.talukas };
  };
  // An identity from before the notice existed, or from an older notice: record that the current one was shown.
  const agree = (citizenId: string) =>
    api.consentVersion().then(({ version }) => (storage.consent() === version ? undefined : api.giveConsent(citizenId).then(() => storage.setConsent(version)))).catch(() => {});
  const known = storage.citizenId();
  if (known) {
    try {
      const session = await start(known);
      void agree(known);
      return session;
    } catch (e) {
      // The remembered id no longer exists (database was reset): register again.
      if (!(e instanceof ApiError && e.status === 401)) throw e;
    }
  }
  const { citizen_id, consent_version } = await api.createCitizen(language);
  storage.setCitizenId(citizen_id);
  storage.setConsent(consent_version);
  return start(citizen_id);
}

/** `photos`: how many of the photos chosen on the draft were stored with the new complaint, and how many were not. */
type Props = { language: Language; t: Strings; onCreated: (ticket: { ticket_id: string; status: string }, photos?: { added: number; lost: number }) => void };

export default function Chat({ language, t, onCreated }: Props) {
  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const [text, setText] = useState("");
  const [reply, setReply] = useState<MessageReply | null>(null);
  const [replyNo, setReplyNo] = useState(0);
  const [talukas, setTalukas] = useState<string[]>([]);
  const [busy, setBusy] = useState<"message" | "voice" | "confirm" | null>(null);
  const [checking, setChecking] = useState(false); // the text box holds a transcript the citizen should check
  const [error, setError] = useState<string | null>(null);
  const [voice, setVoice] = useState<VoiceMode>(null);
  // Opened with the first message, so simply visiting the page creates nothing.
  const session = useRef<Session | null>(null);
  const end = useRef<HTMLDivElement>(null);
  // Extension 5 (docs/DECISIONS.md #181): an unfinished report the server kept, a submission waiting for a
  // connection, and whether the browser says it is offline.
  const [saved, setSaved] = useState<Unfinished | null>(null);
  const [waiting, setWaiting] = useState<Pending | null>(() => pending.load(storage.citizenId()));
  const [attempt, setAttempt] = useState(0);
  const [offline, setOffline] = useState(() => typeof navigator !== "undefined" && navigator.onLine === false);
  const ids = useRef(messageIds());
  const sending = useRef(false);

  useEffect(() => {
    api.health().then((h) => setVoice(voiceMode(h.stt)), () => {});
    const me = storage.citizenId();
    if (me && !pending.load(me)) api.unfinished(me).then((r) => setSaved((now) => now ?? (session.current ? null : r.session)), () => {});
    const on = () => setOffline(false);
    const off = () => setOffline(true);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);

  useEffect(() => {
    if (bubbles.length) end.current?.scrollIntoView({ behavior: "smooth" });
  }, [bubbles, reply, error, checking, waiting]);

  /** Sends the saved submission. Safe to repeat: the server answers with the same complaint number every time. */
  async function submitWaiting(p: Pending) {
    if (sending.current) return;
    sending.current = true;
    setBusy("confirm");
    try {
      const ticket = await api.confirm(p.citizenId, p.sessionId, p.edits, p.location);
      pending.clear();
      setWaiting(null);
      onCreated(ticket);
    } catch (e) {
      if (canRetry(e)) setAttempt((n) => n + 1); // still saved; tried again below
      else {
        pending.clear();
        setWaiting(null);
        setError(t.errorConfirm);
      }
      setBusy(null);
    } finally {
      sending.current = false;
    }
  }

  // While a submission waits: try when the connection comes back, and on a slowing timer in case the browser
  // does not notice (a weak signal often still counts as "online").
  useEffect(() => {
    if (!waiting) return;
    const go = () => void submitWaiting(waiting);
    const timer = window.setTimeout(go, attempt === 0 ? 0 : retryDelay(attempt) * 1000);
    window.addEventListener("online", go);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("online", go);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [waiting, attempt]);

  function resume(u: Unfinished) {
    session.current = { citizenId: storage.citizenId()!, sessionId: u.session_id, talukas: u.talukas };
    setTalukas(u.talukas);
    setBubbles(u.turns.map((turn) => ({ from: turn.role, text: turn.text })));
    setReply(u.reply);
    setReplyNo((n) => n + 1);
    setSaved(null);
  }

  function startNew(u: Unfinished) {
    setSaved(null);
    const me = storage.citizenId();
    if (me) api.discardSession(me, u.session_id).catch(() => {}); // if this fails it is simply offered again
  }

  function show(r: MessageReply, s: Session) {
    setTalukas(s.talukas);
    setReply(r);
    setReplyNo((n) => n + 1);
    setBubbles((b) => [
      ...b,
      { from: "citizen", text: r.transcript },
      { from: "assistant", text: r.clarifying_question ?? r.draft.confirmation_summary },
    ]);
    setText("");
    setChecking(false);
  }

  async function sendRecording(recording: Blob) {
    setBusy("voice");
    setError(null);
    try {
      const s = (session.current ??= await openSession(language));
      const r = await api.sendRecording(s.citizenId, s.sessionId, recording);
      if (r.needs_transcript_check) {
        setText(r.transcript);
        setChecking(true);
      } else show(r, s);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 429 ? t.tooMany : e instanceof ApiError && e.status === 422 ? t.voiceUnclear : t.voiceFailed);
    } finally {
      setBusy(null);
    }
  }

  async function send(message: string) {
    if (!message || busy) return;
    setBusy("message");
    setError(null);
    try {
      const s = (session.current ??= await openSession(language));
      setSaved(null);
      show(await api.sendMessage(s.citizenId, s.sessionId, message, checking ? "voice" : "text", ids.current.for(message)), s);
      ids.current.done();
    } catch (e) {
      // The text stays in the box. Sent again, it carries the same id, so the server counts it once.
      setError(e instanceof ApiError && e.status === 429 ? t.tooMany : e instanceof ApiError ? t.errorNetwork : t.messageKept);
    } finally {
      setBusy(null);
    }
  }

  async function confirm(edits: DraftEdits, location: Location | null, photos: GpsPhoto[] = []) {
    const s = session.current;
    if (!s || busy) return;
    setBusy("confirm");
    setError(null);
    try {
      const ticket = await api.confirm(s.citizenId, s.sessionId, edits, location);
      // The complaint stands whatever happens to a photo: one that fails can be added again from the receipt.
      let lost = 0;
      for (const photo of photos) await api.addPhoto(s.citizenId, ticket.ticket_id, photo).catch(() => { lost += 1; });
      onCreated(ticket, { added: photos.length - lost, lost });
    } catch (e) {
      if (canRetry(e) && !(e instanceof ApiError && e.status === 429)) {
        // The connection dropped. We cannot know whether the server got it, so keep it and send it again:
        // the same session always gives the same complaint and the same number.
        const p: Pending = { citizenId: s.citizenId, sessionId: s.sessionId, edits, location, savedAt: new Date().toISOString() };
        pending.save(p);
        setAttempt(1);
        setWaiting(p);
      } else setError(e instanceof ApiError && e.status === 429 ? t.tooMany : t.errorConfirm);
      setBusy(null);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void send(text.trim());
  }

  return (
    <div className="flex flex-1 flex-col">
      <div className="flex-1 space-y-4 py-5" aria-live="polite">
        <BubbleView from="assistant" text={t.greeting} />
        {saved && !waiting && bubbles.length === 0 && (
          <section data-testid="unfinished" className="animate-rise space-y-3 rounded-2xl border border-line-strong bg-surface p-4 shadow-card">
            <div>
              <h2 className="font-semibold">{t.resumeTitle}</h2>
              <p className="text-sm text-muted">{t.resumeText.replace("{when}", new Date(saved.saved_at).toLocaleString(language === "en" ? "en-IN" : `${language}-IN`, { dateStyle: "medium", timeStyle: "short" }))}</p>
            </div>
            <p className="rounded-lg bg-raised px-3 py-2 text-sm"><span className="line-clamp-2 break-words">{saved.turns.find((turn) => turn.role === "citizen")?.text}</span></p>
            <div className="flex flex-wrap gap-2">
              <Button variant="accent" onClick={() => resume(saved)}>{t.resumeContinue}</Button>
              <Button variant="ghost" onClick={() => startNew(saved)}>{t.resumeNew}</Button>
            </div>
          </section>
        )}
        {bubbles.map((b, i) => (
          <BubbleView key={i} {...b} listen={b.from === "assistant" ? { language, t } : undefined} />
        ))}
        {(busy === "message" || busy === "voice") && <Working text={busy === "voice" ? t.listening : t.thinking} />}
        {checking && !busy && <Notice tone="warn" role="status">{t.heardRight}</Notice>}
        {reply && !reply.needs_clarification && !waiting && busy !== "message" && busy !== "voice" && (
          <DraftCard
            key={replyNo}
            reply={reply}
            talukas={talukas}
            busy={busy !== null}
            t={t}
            onConfirm={confirm}
            checkPhoto={(file) => api.checkPhoto(session.current!.citizenId, file)}
            onDescriptionChange={(d) => void send(d)}
          />
        )}
        {waiting && (
          <div data-testid="pending-submission" role="status" className="animate-rise space-y-2 rounded-2xl border border-warn-text bg-surface p-4">
            <p className="text-sm">{busy === "confirm" ? t.pendingSending : t.pendingSaved}</p>
            <Button size="sm" variant="accent" disabled={busy !== null} onClick={() => void submitWaiting(waiting)}>{t.pendingTry}</Button>
          </div>
        )}
        {offline && !waiting && <Notice tone="warn" role="status" data-testid="offline">{t.offlineNote}</Notice>}
        {error && <Notice>{error}</Notice>}
        <div ref={end} />
      </div>
      <form onSubmit={submit} className="sticky bottom-0 -mx-4 border-t border-line bg-canvas px-4 py-3">
        <div className="flex items-end gap-2 rounded-2xl border border-line-strong bg-surface p-2 shadow-card focus-within:border-brand">
          <textarea
            aria-label={t.placeholder}
            className="min-h-11 flex-1 resize-none bg-transparent px-2 py-2 outline-none placeholder:text-faint"
            rows={2}
            maxLength={4000}
            placeholder={t.placeholder}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          {voice === "server" && <Recorder t={t} disabled={busy !== null} onRecording={(r) => void sendRecording(r)} onBlocked={() => setError(t.micBlocked)} />}
          {voice === "browser" && (
            <Dictation
              t={t}
              language={language}
              disabled={busy !== null}
              onHeard={(heard) => {
                // Always checked by the citizen: the browser gives no measure of how sure it is.
                setError(null);
                setText((before) => [before.trim(), heard].filter(Boolean).join(" "));
                setChecking(true);
              }}
              onProblem={(kind) => setError(kind === "blocked" ? t.micBlocked : kind === "unclear" ? t.voiceUnclear : t.voiceFailed)}
            />
          )}
          <Button type="submit" variant="accent" aria-label={t.send} className="!min-h-11 !rounded-xl" disabled={busy !== null || waiting !== null || !text.trim()}>
            <span className="hidden sm:inline">{t.send}</span>
            <SendHorizontal className="size-4" aria-hidden />
          </Button>
        </div>
        {voice === "browser" && <p className="mt-1.5 px-1 text-xs text-muted" data-testid="browser-voice-note">{t.browserVoiceNote}</p>}
      </form>
    </div>
  );
}

const Avatar = () => (
  <span className="mt-1 grid size-8 shrink-0 place-items-center rounded-full bg-brand-soft text-brand-text" aria-hidden>
    <Bot className="size-4" />
  </span>
);

function Working({ text }: { text: string }) {
  return (
    <div className="flex items-start gap-2">
      <Avatar />
      <p className="flex items-center gap-2 rounded-2xl rounded-tl-sm border border-line bg-surface px-4 py-2.5 text-sm text-muted">
        <span className="flex gap-1" aria-hidden>
          {[0, 1, 2].map((i) => (
            <span key={i} className="size-1.5 animate-dot rounded-full bg-faint" style={{ animationDelay: `${i * 0.15}s` }} />
          ))}
        </span>
        {text}
      </p>
    </div>
  );
}

function BubbleView({ from, text, listen }: Bubble & { listen?: { language: Language; t: Strings } }) {
  if (from === "citizen")
    return (
      <div className="flex animate-rise justify-end">
        <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-tr-sm bg-brand px-4 py-2.5 text-on-brand">{text}</p>
      </div>
    );
  return (
    <div className="flex animate-rise items-start gap-2">
      <Avatar />
      <div className="max-w-[85%] space-y-1.5">
        <p className="whitespace-pre-wrap break-words rounded-2xl rounded-tl-sm border border-line bg-surface px-4 py-2.5 shadow-card">{text}</p>
        {listen && <Listen text={text} {...listen} />}
      </div>
    </div>
  );
}
