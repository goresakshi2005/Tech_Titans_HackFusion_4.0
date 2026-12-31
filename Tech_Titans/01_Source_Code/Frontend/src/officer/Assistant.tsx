// The officer's assistant (docs/DECISIONS.md #196): ask the console in words, typed or spoken, in English, Hindi or
// Marathi. The server picks a read-only look-up and writes the reply; this panel shows it and can read it aloud.
// A change is only prepared by the server (#197): it is made when the officer confirms it here, through the same
// action endpoint as the buttons on the complaint.
// On a wide screen the panel is docked beside the Dashboard and can be folded to a strip (#202); on the other pages,
// and on a narrow screen, it opens from the button in the page head.
import { Check, ChevronsRight, Loader2, MessageSquareText, Send, Volume2, VolumeX, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation, useNavigate } from "react-router-dom";
import Recorder, { Dictation, voiceMode, type VoiceMode } from "../citizen/Recorder";
import { api } from "../shared/api";
import { strings, type Language } from "../shared/i18n";
import { speak, voiceFor } from "../shared/speech";
import { sharedWords } from "./Actions";
import { review, token, type AskLanguage, type AssistantReply, type AssistantRow, type AssistantTurn } from "./api";

const LANGUAGE_KEY = "nivaran.assistant_language";
const SPEAK_KEY = "nivaran.assistant_speak";
const KEPT_TURNS = 4;
const CHOICES: [AskLanguage, string][] = [["auto", "Auto"], ["en", "English"], ["hi", "हिंदी"], ["mr", "मराठी"]];

type Words = {
  title: string; hint: string; placeholder: string; send: string; thinking: string; speaking: string; open: string;
  late: string; sensitive: string; failed: string; examples: string[];
  confirm: string; cancel: string; cancelled: string; done: string; refused: string; nothing: string; working: string; note: string;
  columns: { due: string; count: string; overdue: string };
  numbers: { open: string; waiting: string; overdue: string; sensitive: string; today: string };
};
export const WORDS: Record<Language, Words> = {
  en: {
    title: "Assistant", hint: "Ask in English, Hindi or Marathi. It looks things up, and can prepare a change for you to confirm.",
    placeholder: "Ask about complaints…", send: "Send", thinking: "Looking it up…", speaking: "Speaking…", open: "Open complaint",
    late: "Overdue", sensitive: "Sensitive", failed: "That did not work. Please try again.",
    confirm: "Confirm", cancel: "Cancel", cancelled: "Cancelled. Nothing was changed.", done: "Done. {id} is now {status}.", refused: "That was not done:",
    nothing: "There is nothing waiting to be confirmed.", working: "Doing it…", note: "Nothing changes until you confirm.",
    examples: ["Today's overview", "Show pending complaints", "Overdue complaints by department", "Show sensitive complaints"],
    columns: { due: "Due", count: "Complaints", overdue: "Overdue" },
    numbers: { open: "Open", waiting: "Waiting for an officer", overdue: "Past the deadline", sensitive: "Sensitive", today: "Filed today" },
  },
  hi: {
    title: "सहायक", hint: "हिंदी, मराठी या अंग्रेज़ी में पूछें। यह जानकारी दिखाता है और आपकी पुष्टि के लिए बदलाव तैयार कर सकता है।",
    placeholder: "शिकायतों के बारे में पूछें…", send: "भेजें", thinking: "खोज रहा हूँ…", speaking: "बोल रहा हूँ…", open: "शिकायत खोलें",
    late: "देरी", sensitive: "संवेदनशील", failed: "यह नहीं हो पाया। कृपया दोबारा कोशिश करें।",
    confirm: "पुष्टि करें", cancel: "रद्द करें", cancelled: "रद्द किया गया। कुछ भी नहीं बदला।", done: "हो गया। {id} की स्थिति अब {status} है।", refused: "यह नहीं किया गया:",
    nothing: "पुष्टि के लिए कुछ भी लंबित नहीं है।", working: "कर रहा हूँ…", note: "आपकी पुष्टि तक कुछ नहीं बदलेगा।",
    examples: ["आज की स्थिति बताओ", "लंबित शिकायतें दिखाओ", "विभाग के अनुसार देरी वाली शिकायतें", "संवेदनशील शिकायतें दिखाओ"],
    columns: { due: "समय-सीमा", count: "शिकायतें", overdue: "देरी" },
    numbers: { open: "खुली", waiting: "अधिकारी की प्रतीक्षा में", overdue: "समय-सीमा पार", sensitive: "संवेदनशील", today: "आज दर्ज" },
  },
  mr: {
    title: "सहाय्यक", hint: "मराठी, हिंदी किंवा इंग्रजीत विचारा. हा माहिती दाखवतो आणि तुमच्या पुष्टीसाठी बदल तयार करू शकतो.",
    placeholder: "तक्रारींबद्दल विचारा…", send: "पाठवा", thinking: "शोधत आहे…", speaking: "बोलत आहे…", open: "तक्रार उघडा",
    late: "उशीर", sensitive: "संवेदनशील", failed: "हे झाले नाही. कृपया पुन्हा प्रयत्न करा.",
    confirm: "पुष्टी करा", cancel: "रद्द करा", cancelled: "रद्द केले. काहीही बदलले नाही.", done: "झाले. {id} ची स्थिती आता {status} आहे.", refused: "हे केले नाही:",
    nothing: "पुष्टीसाठी काहीही प्रलंबित नाही.", working: "करत आहे…", note: "तुम्ही पुष्टी करेपर्यंत काहीही बदलणार नाही.",
    examples: ["आजचा आढावा सांग", "प्रलंबित तक्रारी दाखव", "विभागानुसार उशीर झालेल्या तक्रारी", "संवेदनशील तक्रारी दाखव"],
    columns: { due: "मुदत", count: "तक्रारी", overdue: "उशीर" },
    numbers: { open: "खुल्या", waiting: "अधिकाऱ्याच्या प्रतीक्षेत", overdue: "मुदत संपलेल्या", sensitive: "संवेदनशील", today: "आज दाखल" },
  },
};

const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "–");
const TAG = "rounded px-1.5 py-0.5 text-[11px] font-semibold";

function Row({ row, words, onOpen }: { row: AssistantRow; words: Words; onOpen: (id: string) => void }) {
  return (
    <li data-testid="assistant-row" className="py-2">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <button type="button" onClick={() => onOpen(row.ticket_id)} className="font-mono font-semibold text-brand-text underline underline-offset-2 hover:no-underline">{row.ticket_id}</button>
        {/* Status and priority are the system's own values: they are shown as they are stored, in every language. */}
        <span className={`${TAG} border border-line-strong text-muted`}>{row.status}</span>
        <span className={`${TAG} border border-line-strong text-muted`}>{row.priority}</span>
        {row.sensitive && <span className={`${TAG} bg-brand-soft text-brand-text`}>{words.sensitive}</span>}
        {row.overdue && <span className={`${TAG} bg-danger text-white`}>{words.late}</span>}
      </p>
      <p className="mt-1 break-words text-ink">{row.category ?? "–"}<span className="text-muted"> · {row.department ?? "–"}</span></p>
      <p className="mt-0.5 break-words text-faint">{[row.place, `${words.columns.due}: ${day(row.due_at)}`].filter(Boolean).join(" · ")}</p>
    </li>
  );
}

/** What one reply shows under its sentence: a table, counts, one complaint or today's numbers. */
export function ReplyView({ reply, onOpen }: { reply: AssistantReply; onOpen: (id: string) => void }) {
  const words = WORDS[reply.language];
  const head = "pb-1 pr-2 text-left text-[11px] font-semibold uppercase tracking-wide text-faint";
  const rows = (reply.kind === "ticket" || reply.kind === "confirm") && reply.ticket ? [reply.ticket] : reply.kind === "list" ? reply.rows ?? [] : [];
  if (rows.length)
    return (
      <ul data-testid="assistant-table" className="mt-2 divide-y divide-line border-t border-line text-xs">
        {rows.map((row) => <Row key={row.ticket_id} row={row} words={words} onOpen={onOpen} />)}
      </ul>
    );
  if (reply.kind === "counts" && reply.counts)
    return (
      <table data-testid="assistant-counts" className="mt-2 w-full text-xs">
        <thead><tr><th className={head} /><th className={`${head} text-right`}>{words.columns.count}</th><th className={`${head} text-right`}>{words.columns.overdue}</th></tr></thead>
        <tbody>
          {reply.counts.map((c) => (
            <tr key={c.label} className="border-t border-line">
              <td className="py-1.5 pr-2">{c.label}</td>
              <td className="py-1.5 pr-2 text-right font-semibold tabular-nums">{c.count}</td>
              <td className={`py-1.5 text-right tabular-nums ${c.overdue ? "font-semibold text-danger" : "text-faint"}`}>{c.overdue}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  if (reply.kind === "overview" && reply.numbers) {
    const n = reply.numbers;
    const tiles: [string, number][] = [[words.numbers.open, n.open], [words.numbers.waiting, n.waiting], [words.numbers.overdue, n.overdue], [words.numbers.sensitive, n.sensitive], [words.numbers.today, n.today]];
    return (
      <dl data-testid="assistant-numbers" className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
        {tiles.map(([label, value]) => (
          <div key={label} className="rounded-lg border border-line bg-surface px-2.5 py-2">
            <dd className="text-lg font-semibold tabular-nums text-ink">{value}</dd>
            <dt className="text-muted">{label}</dt>
          </div>
        ))}
      </dl>
    );
  }
  return null;
}

export type Outcome = "working" | "done" | "cancelled" | "refused";
type Message = { id: number; mine: boolean; text: string; reply?: AssistantReply; outcome?: Outcome };

/** The card under a prepared change: what will be sent, and the two buttons. Once answered the buttons are gone. */
export function ConfirmCard({ reply, outcome, onConfirm, onCancel }: { reply: AssistantReply; outcome?: Outcome; onConfirm: () => void; onCancel: () => void }) {
  const words = WORDS[reply.language];
  const said = reply.proposal?.body.resolution_text ?? reply.proposal?.body.note;
  return (
    <div data-testid="assistant-confirm" data-outcome={outcome ?? "waiting"} className="mt-2 rounded-xl border border-line-strong bg-surface p-3 text-xs">
      {said && <p data-testid="assistant-said" className="mb-2 whitespace-pre-wrap break-words border-l-2 border-line-strong pl-2 text-ink">{said}</p>}
      {!outcome && (
        <>
          <p className="text-muted">{words.note}</p>
          <div className="mt-2 flex gap-2">
            <button type="button" data-testid="assistant-yes" onClick={onConfirm} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-accent px-3 font-semibold text-on-accent"><Check className="size-3.5" aria-hidden />{words.confirm}</button>
            <button type="button" data-testid="assistant-no" onClick={onCancel} className="min-h-9 rounded-lg border border-line-strong px-3 font-medium text-ink hover:bg-raised">{words.cancel}</button>
          </div>
        </>
      )}
      {outcome === "working" && <p className="flex items-center gap-2 text-muted"><Loader2 className="size-3.5 animate-spin" aria-hidden />{words.working}</p>}
      {outcome === "cancelled" && <p className="text-muted">{words.cancelled}</p>}
    </div>
  );
}

/** The requests the server should know about for a follow-up: the tool each reply named and what it showed. */
export function turns(messages: Message[]): AssistantTurn[] {
  return messages
    .filter((m) => m.reply?.tool && m.reply.kind !== "confirm")
    .slice(-KEPT_TURNS)
    .map((m) => ({ tool: m.reply!.tool!.name, args: m.reply!.tool!.args, shown: (m.reply!.rows ?? (m.reply!.ticket ? [m.reply!.ticket] : [])).map((r) => r.ticket_id) }));
}

const stored = (key: string): string | null => {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
};
const store = (key: string, value: string) => {
  try {
    sessionStorage.setItem(key, value); // kept for this sign-in session only
  } catch {
    /* private mode: the choice lasts until the page is closed */
  }
};

/** Reads a reply aloud with a voice of this browser. Marathi falls back to a Hindi voice (same script) when the
 *  browser has no Marathi one. Resolves when it has finished, or at once when there is no voice. */
function sayAloud(text: string, language: Language): Promise<void> {
  return new Promise((done) => {
    const voices = typeof window !== "undefined" && "speechSynthesis" in window ? window.speechSynthesis.getVoices() : [];
    const at = voiceFor(language, voices);
    const voice = voices[at] ?? (language === "mr" ? voices[voiceFor("hi", voices)] : undefined);
    if (voice) speak(text, voice, done);
    else done();
  });
}

type DockProps = { /** Where the panel is docked on a wide screen; none on a narrow one. */ dock?: HTMLElement | null; folded?: boolean; onFold?: (folded: boolean) => void };

export default function Assistant({ dock = null, folded = false, onFold }: DockProps) {
  const [open, setOpen] = useState(false);
  const docked = dock !== null;
  const shown = docked ? !folded : open;
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [state, setState] = useState<"idle" | "thinking" | "speaking">("idle");
  const [language, setLanguage] = useState<AskLanguage>(() => (CHOICES.map(([code]) => code).find((code) => code === stored(LANGUAGE_KEY)) ?? "auto"));
  const [aloud, setAloud] = useState(() => stored(SPEAK_KEY) !== "off");
  const [voice, setVoice] = useState<VoiceMode>(null);
  const [canSpeak, setCanSpeak] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const newest = useRef<HTMLDivElement>(null);
  const next = useRef(1);
  const navigate = useNavigate();
  const location = useLocation();
  // "This complaint": the one open in the review queue, if any.
  const current = location.pathname.endsWith("/queue") ? new URLSearchParams(location.search).get("ticket") : null;

  useEffect(() => {
    if (!shown) return;
    api.health().then((h) => {
      setVoice(voiceMode(h.stt));
      setCanSpeak(h.tts === "browser" && "speechSynthesis" in window);
    }, () => {});
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !docked) setOpen(false);
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
    };
  }, [shown, docked]);
  useEffect(() => {
    // A new reply is shown from its first line; the "looking it up" line is shown at the bottom.
    // Only the list of messages is moved: the page beside a docked panel stays where the officer left it.
    const box = list.current;
    if (!box) return;
    box.scrollTop = state === "thinking" || !newest.current ? box.scrollHeight : newest.current.offsetTop - 8;
  }, [messages, state]);
  useEffect(() => {
    return () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel(); // leaving stops the voice
    };
  }, []);

  if (!token.get()) return null;
  const shownLanguage: Language = language === "auto" ? [...messages].reverse().find((m) => m.reply)?.reply?.language ?? "en" : language;
  const words = WORDS[shownLanguage];
  const busy = state === "thinking";
  const add = (mine: boolean, text: string, reply?: AssistantReply) => setMessages((all) => [...all, { id: next.current++, mine, text, reply }]);

  const settle = (id: number, outcome: Outcome) => setMessages((all) => all.map((m) => (m.id === id ? { ...m, outcome } : m)));
  /** The officer confirmed: the prepared body goes to the action endpoint, which checks it and writes the audit row. */
  async function confirm(m: Message) {
    const auth = token.get();
    const proposal = m.reply?.proposal;
    if (!auth || !proposal || m.outcome) return;
    const spoken = m.reply!.language;
    settle(m.id, "working");
    try {
      const done = await review.act(auth, proposal.ticket_id, proposal.body);
      settle(m.id, "done");
      const short = WORDS[spoken].done.replace("{id}", proposal.ticket_id).replace("{status}", done.status);
      add(false, [short, done.warning, sharedWords(done.also_applied)].filter(Boolean).join(" "));
      navigate(`/officer/queue?ticket=${encodeURIComponent(proposal.ticket_id)}&at=${Date.now()}`); // the complaint, as it is now
      if (aloud && canSpeak) {
        setState("speaking");
        await sayAloud(short, spoken);
      }
    } catch (e) {
      settle(m.id, "refused");
      add(false, `${WORDS[spoken].refused} ${e instanceof Error ? e.message : ""}`.trim());
    }
    setState("idle");
  }
  function cancel(m: Message) {
    if (!m.outcome) settle(m.id, "cancelled");
  }

  async function show(reply: AssistantReply) {
    if (reply.kind === "answer") {
      // "Yes" or "no", typed or spoken: it answers the change that is waiting, if there is one.
      const waiting = [...messages].reverse().find((m) => m.reply?.kind === "confirm" && !m.outcome);
      setState("idle");
      if (!waiting) return add(false, WORDS[reply.language].nothing);
      return reply.answer === "yes" ? confirm(waiting) : cancel(waiting);
    }
    add(false, reply.text, reply);
    if (reply.kind === "navigate" && reply.page) navigate(`/officer/${reply.page === "dashboard" ? "" : reply.page}`);
    if (aloud && canSpeak) {
      setState("speaking");
      await sayAloud(reply.text, reply.language);
    }
    setState("idle");
  }
  async function send(text: string) {
    const auth = token.get();
    const asked = text.trim();
    if (!auth || !asked || busy) return;
    window.speechSynthesis?.cancel();
    setDraft("");
    add(true, asked);
    setState("thinking");
    try {
      await show(await review.ask(auth, asked, language, turns(messages), current));
    } catch {
      add(false, words.failed);
      setState("idle");
    }
  }
  async function sendRecording(recording: Blob) {
    const auth = token.get();
    if (!auth || busy) return;
    window.speechSynthesis?.cancel();
    setState("thinking");
    try {
      const reply = await review.askByVoice(auth, recording, language, turns(messages), current);
      if (reply.heard) add(true, reply.heard); // what was understood, so a wrong hearing is seen at once
      await show(reply);
    } catch {
      add(false, words.failed);
      setState("idle");
    }
  }
  const openComplaint = (id: string) => navigate(`/officer/queue?ticket=${encodeURIComponent(id)}&at=${Date.now()}`);
  const t = strings[shownLanguage];
  const problem = (kind: "blocked" | "unclear" | "failed") => add(false, kind === "blocked" ? t.micBlocked : kind === "unclear" ? t.voiceUnclear : t.voiceFailed);

  const panel = shown && (
        <section data-testid="assistant-panel" data-docked={docked} aria-label={words.title}
          className={docked ? "flex h-full w-[22rem] flex-col overflow-hidden border-l border-line bg-surface 2xl:w-[24rem]"
            : "fixed bottom-4 right-4 z-40 flex h-[min(40rem,calc(100dvh-2rem))] w-[min(32rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-pop"}>
          <header className="flex items-center gap-2 border-b border-line px-4 py-2.5">
            {docked && <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-chrome text-white"><MessageSquareText className="size-4" aria-hidden /></span>}
            <h2 className="mr-auto text-sm font-semibold">{words.title}</h2>
            <select
              data-testid="assistant-language" aria-label="Language" value={language}
              onChange={(e) => {
                setLanguage(e.target.value as AskLanguage);
                store(LANGUAGE_KEY, e.target.value);
              }}
              className="rounded-lg border border-line-strong bg-surface px-2 py-1 text-xs text-ink"
            >
              {CHOICES.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
            </select>
            {canSpeak && (
              <button
                type="button" data-testid="assistant-aloud" aria-pressed={aloud} aria-label="Read replies aloud" title="Read replies aloud"
                onClick={() => {
                  if (aloud) window.speechSynthesis?.cancel();
                  setAloud(!aloud);
                  store(SPEAK_KEY, aloud ? "off" : "on");
                }}
                className="grid size-8 place-items-center rounded-lg text-muted hover:bg-raised hover:text-ink"
              >
                {aloud ? <Volume2 className="size-4" aria-hidden /> : <VolumeX className="size-4" aria-hidden />}
              </button>
            )}
            {docked
              ? <button type="button" data-testid="assistant-fold" aria-label="Fold the assistant away" title="Fold away" onClick={() => onFold?.(true)} className="grid size-8 place-items-center rounded-lg text-muted hover:bg-raised hover:text-ink"><ChevronsRight className="size-4" aria-hidden /></button>
              : <button type="button" aria-label="Close" onClick={() => setOpen(false)} className="grid size-8 place-items-center rounded-lg text-muted hover:bg-raised hover:text-ink"><X className="size-4" aria-hidden /></button>}
          </header>
          <div ref={list} className="relative flex-1 space-y-3 overflow-y-auto px-4 py-3 text-sm" aria-live="polite">
            {!messages.length && (
              <div data-testid="assistant-empty">
                <p className="text-muted">{words.hint}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {words.examples.map((example) => (
                    <button key={example} type="button" data-testid="assistant-example" onClick={() => void send(example)} className="rounded-full border border-line-strong px-3 py-1.5 text-xs text-brand-text hover:bg-brand-soft">{example}</button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, i) =>
              m.mine ? (
                <p key={m.id} data-testid="assistant-mine" className="ml-auto w-fit max-w-[85%] break-words rounded-2xl rounded-br-sm bg-brand-soft px-3 py-2 text-ink">{m.text}</p>
              ) : (
                <div key={m.id} ref={i === messages.length - 1 ? newest : undefined} data-testid="assistant-reply" lang={m.reply?.language} className="scroll-mt-2 rounded-2xl rounded-bl-sm bg-raised px-3 py-2">
                  <p className="break-words text-ink">{m.text}</p>
                  {m.reply && <ReplyView reply={m.reply} onOpen={openComplaint} />}
                  {m.reply?.kind === "confirm" && <ConfirmCard reply={m.reply} outcome={m.outcome} onConfirm={() => void confirm(m)} onCancel={() => cancel(m)} />}
                  {m.reply?.kind === "ticket" && m.reply.ticket && (
                    <button type="button" onClick={() => openComplaint(m.reply!.ticket!.ticket_id)} className="mt-2 rounded-lg border border-line-strong px-3 py-1.5 text-xs font-medium text-brand-text hover:bg-brand-soft">{WORDS[m.reply.language].open}</button>
                  )}
                </div>
              ),
            )}
            {state !== "idle" && (
              <p data-testid="assistant-state" className="flex items-center gap-2 text-xs text-muted">
                {state === "thinking" ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Volume2 className="size-3.5" aria-hidden />}
                {state === "thinking" ? words.thinking : words.speaking}
              </p>
            )}
          </div>
          <form
            className="flex items-center gap-2 border-t border-line px-3 py-2.5"
            onSubmit={(e) => {
              e.preventDefault();
              void send(draft);
            }}
          >
            {voice === "server" && <Recorder t={t} disabled={busy} onRecording={(recording) => void sendRecording(recording)} onBlocked={() => problem("blocked")} />}
            {voice === "browser" && <Dictation t={t} language={shownLanguage} disabled={busy} onHeard={(text) => void send(text)} onProblem={problem} />}
            <input
              data-testid="assistant-input" value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={500} placeholder={words.placeholder} aria-label={words.placeholder}
              className="min-h-11 min-w-0 flex-1 rounded-xl border border-line-strong bg-surface px-3 text-sm text-ink placeholder:text-faint"
            />
            <button type="submit" data-testid="assistant-send" disabled={busy || !draft.trim()} aria-label={words.send} title={words.send} className="grid size-11 shrink-0 place-items-center rounded-xl bg-accent text-on-accent disabled:opacity-40">
              <Send className="size-4" aria-hidden />
            </button>
          </form>
        </section>
  );
  if (docked)
    return createPortal(
      folded ? (
        <div className="flex h-full w-12 flex-col items-center gap-3 border-l border-line bg-surface pt-3" data-testid="assistant-strip">
          <button type="button" data-testid="assistant-unfold" aria-label="Open the assistant" title="Open the assistant" onClick={() => onFold?.(false)}
            className="grid size-9 place-items-center rounded-lg border border-line text-brand-text hover:bg-brand-soft"><MessageSquareText className="size-4.5" aria-hidden /></button>
          <span className="text-xs font-semibold uppercase tracking-widest text-faint [writing-mode:vertical-rl]">{words.title}</span>
        </div>
      ) : panel,
      dock,
    );
  return (
    <>
      <button
        type="button" data-testid="assistant-button" aria-expanded={open} aria-label="Assistant" title="Assistant" onClick={() => setOpen(!open)}
        className={`inline-flex h-10 items-center gap-2 rounded-full border py-1 pl-1 pr-1 text-sm font-semibold transition-colors sm:pr-3.5 ${open ? "border-brand bg-brand-soft text-brand-text" : "border-line bg-surface text-ink hover:bg-raised"}`}
      >
        <span className="grid size-8 shrink-0 place-items-center rounded-full bg-chrome text-white"><MessageSquareText className="size-4" aria-hidden /></span>
        <span className="hidden sm:inline">{words.title}</span>
      </button>
      {panel}
    </>
  );
}
