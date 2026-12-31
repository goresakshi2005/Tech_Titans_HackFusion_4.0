import { ArrowRight, Camera, Keyboard, LogIn, LogOut, Mail, Mic, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { authApi, authStorage } from "../auth/authApi";
import HealthBanner from "../shared/HealthBanner";
import { api } from "../shared/api";
import { LANGUAGES, strings, type Language, type Strings } from "../shared/i18n";
import { usePolling } from "../shared/usePolling";
import { percent } from "../ui/charts";
import { Brand, FlagLine, FOOT_LINK, Masthead, SiteFooter, TopStrip } from "../ui/Frame";
import { Button, CARD, INPUT, Notice, TextSizeSwitch, ThemeSwitch } from "../ui/kit";
import Chat from "./Chat";
import ConsentNotice, { usePhotoCheck } from "./ConsentNotice";
import { AddPhoto } from "./Photos";
import EmailUpdates from "./EmailUpdates";
import Receipt from "./Receipt";
import { voiceMode } from "./Recorder";
import { storage } from "./storage";
import Tracker, { Where } from "./Tracker";

const LOCALE: Record<Language, string> = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" };
const EYEBROW = "text-xs font-bold uppercase tracking-widest text-accent-text";

// Language picker, chat (typed or spoken) with draft confirmation, receipt and tracker, inside the frame of a
// public-service site (docs/DECISIONS.md #174).
export default function CitizenApp() {
  const navigate = useNavigate();
  const [language, setLanguage] = useState<Language | null>(storage.language);
  // These pages sit behind a signed-in account (auth/RequireAuth, docs/DECISIONS.md #175). The one visitor here
  // without one came by the QR code on a kiosk receipt, and sees only that complaint.
  const authToken = authStorage.token();
  // A link from a QR code names one ticket: open the tracker on it.
  const [linked] = useState(() => ticketFromLink(window.location.search));
  const [guest] = useState(() => guestFromLink(window.location.search));
  const photoCheck = usePhotoCheck();
  const [view, setView] = useState<"home" | "chat" | "tracker">(linked ? "tracker" : "home");
  const [created, setCreated] = useState<string | null>(null);
  const [createdPhotos, setCreatedPhotos] = useState({ added: 0, lost: 0 });
  const [selected, setSelected] = useState<string | null>(linked);

  async function handleSignOut() {
    if (authToken) {
      await authApi.logout(authToken).catch(() => {});
    }
    authStorage.clear();
    storage.setCitizenId(null);
    navigate("/welcome", { replace: true });
  }

  function choose(code: Language) {
    storage.setLanguage(code);
    setLanguage(code);
  }

  if (!language) return <Welcome onChoose={choose} />;

  const t = strings[language];
  const citizenId = storage.citizenId();
  const go = (name: "home" | "chat" | "tracker") => {
    setView(name);
    setSelected(null);
  };
  const tab = (name: "home" | "chat" | "tracker", label: string) => (
    <button
      data-testid={`nav-${name}`}
      aria-current={view === name ? "page" : undefined}
      className={`border-b-[3px] px-3 py-3 text-sm font-semibold text-white transition-colors sm:px-4 ${view === name ? "border-saffron bg-chrome" : "border-transparent hover:bg-chrome"}`}
      onClick={() => go(name)}
    >
      {label}
    </button>
  );
  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink" lang={language}>
      <HealthBanner citizenText={t.aiOff} />
      <header className="print:hidden">
        <TopStrip>
          <a href="#main" className="py-1 underline underline-offset-2 hover:no-underline">{t.skipToContent}</a>
          <div className="ml-auto flex shrink-0 items-center gap-1">
            <select
              aria-label={t.changeLanguage}
              className="rounded border border-line-strong bg-surface px-2 py-1 text-sm"
              value={language}
              onChange={(e) => choose(e.target.value as Language)}
            >
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>
              ))}
            </select>
            <TextSizeSwitch label={t.textSize} />
            <ThemeSwitch label={t.theme} />
            {authToken ? (
              <button
                type="button"
                data-testid="sign-out"
                aria-label={t.signOut}
                title={t.signOut}
                onClick={() => void handleSignOut()}
                className="ml-1 inline-flex items-center gap-1 rounded border border-line-strong bg-surface px-2 py-1 text-sm text-muted hover:text-ink"
              >
                <LogOut className="size-4" aria-hidden />
                <span className="hidden sm:inline">{t.signOut}</span>
              </button>
            ) : (
              <Link
                to="/welcome"
                data-testid="sign-in"
                aria-label={t.signIn}
                title={t.signIn}
                className="ml-1 inline-flex items-center gap-1 rounded border border-line-strong bg-surface px-2 py-1 text-sm text-muted hover:text-ink"
              >
                <LogIn className="size-4" aria-hidden />
                <span className="hidden sm:inline">{t.signIn}</span>
              </Link>
            )}
          </div>
        </TopStrip>
        <FlagLine />
        <Masthead brand={<button aria-label={t.navHome} onClick={() => go("home")}><Brand subtitle={t.govSubtitle} /></button>} />
        <nav className="bg-chrome-lift">
          <div className="mx-auto flex w-full max-w-5xl flex-wrap px-1 sm:px-4">
            {tab("home", t.navHome)}
            {tab("chat", t.fileComplaint)}
            {tab("tracker", t.myComplaints)}
          </div>
        </nav>
      </header>
      <main id="main" className="mx-auto flex w-full max-w-5xl flex-1 flex-col px-4">
        {view === "home" && (
          <Home
            t={t}
            onStart={() => setView("chat")}
            onTrack={(id) => {
              setSelected(id);
              setView("tracker");
            }}
          />
        )}
        {view === "tracker" && <Tracker {...{ language, t, selected, guest }} onSelect={setSelected} />}
        {view === "chat" && created && (
          <Filed
            key={created}
            {...{ language, t, citizenId, photoCheck }}
            ticketId={created}
            photos={createdPhotos}
            onTrack={() => {
              setSelected(created);
              setView("tracker");
              setCreated(null);
            }}
            onAnother={() => setCreated(null)}
          />
        )}
        {/* Hidden, not removed, while the tracker is open: switching tabs must not lose a half-written complaint. */}
        {!created && (
          <div className={view === "chat" ? "mx-auto flex w-full max-w-2xl flex-1 flex-col" : "hidden"}>
            <Chat language={language} t={t} onCreated={(ticket, photos) => { setCreatedPhotos(photos ?? { added: 0, lost: 0 }); setCreated(ticket.ticket_id); setView("chat"); }} />
          </div>
        )}
      </main>
      <SiteFooter>
        <nav aria-label={t.moreFigures} className="flex flex-wrap gap-x-6 gap-y-2">
          <Link data-testid="public-link" to="/public" className={FOOT_LINK}>{t.moreFigures}</Link>
          <Link data-testid="whatsapp-link" to="/whatsapp" className={FOOT_LINK}>{t.moreWa}</Link>
          <Link data-testid="kiosk-link" to="/kiosk" className={FOOT_LINK}>{t.kioskLink}</Link>
          <Link to="/officer" className={FOOT_LINK}>{t.forOfficers}</Link>
        </nav>
      </SiteFooter>
    </div>
  );
}

const TICKET = /^NVR-\d{6,}$/;

/** The ticket number in `?track=`, or null. Anything that is not a ticket number is ignored. */
export function ticketFromLink(search: string): string | null {
  const value = new URLSearchParams(search).get("track")?.trim().toUpperCase() ?? "";
  return TICKET.test(value) ? value : null;
}

const KEY = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

/** A kiosk receipt names the ticket and the throwaway identity that filed it. The key is taken out of the address bar
 * at once, and a phone that has never filed anything keeps it, so the complaint shows under "My complaints" later. */
export function guestFromLink(search: string, keep = true): { ticketId: string; citizenId: string } | null {
  const ticketId = ticketFromLink(search);
  const key = new URLSearchParams(search).get("key")?.trim().toLowerCase() ?? "";
  if (!ticketId || !KEY.test(key)) return null;
  if (keep) {
    if (!storage.citizenId()) storage.setCitizenId(key);
    window.history.replaceState(null, "", `${window.location.pathname}?track=${ticketId}`);
  }
  return { ticketId, citizenId: key };
}

type FiledProps = { ticketId: string; citizenId: string | null; language: Language; t: Strings; photoCheck: boolean; onTrack: () => void; onAnother: () => void;
  /** Photos chosen on the draft: how many were stored with the complaint and how many could not be. */
  photos?: { added: number; lost: number } };

/** After filing: the receipt on one side, where the file is on the other. */
function Filed({ ticketId, citizenId, language, t, photoCheck, onTrack, onAnother, photos }: FiledProps) {
  const { data } = usePolling(ticketId, () => (citizenId ? api.complaint(citizenId, ticketId) : Promise.resolve(null)));
  const date = (ts: string) => new Date(ts).toLocaleDateString(LOCALE[language], { dateStyle: "medium" });
  const when = (ts: string) => new Date(ts).toLocaleString(LOCALE[language], { dateStyle: "medium", timeStyle: "short" });
  return (
    <div className="grid animate-rise items-start gap-8 py-8 lg:grid-cols-2" data-testid="filed">
      <section className="min-w-0 space-y-3">
        <h1 className={EYEBROW}>{t.createdTitle}</h1>
        <Receipt ticketId={ticketId} data={data} t={t} date={date} />
        {citizenId && <Also citizenId={citizenId} ticketId={ticketId} t={t} photoCheck={photoCheck} sent={photos} />}
      </section>
      <section className="min-w-0 space-y-3 print:hidden">
        <h2 className={EYEBROW}>{t.moveTitle}</h2>
        {data && <Where data={data} t={t} when={when} />}
        <div className="grid gap-3 pt-2 sm:grid-cols-2">
          <Button data-testid="track" variant="accent" size="lg" onClick={onTrack}>{t.track} <ArrowRight className="size-4" aria-hidden /></Button>
          <Button size="lg" onClick={onAnother}>{t.newComplaint}</Button>
        </div>
      </section>
    </div>
  );
}

/** The optional extras after filing. One is open at a time, so the screen stays about the complaint itself. */
function Also({ citizenId, ticketId, t, photoCheck, sent }: { citizenId: string; ticketId: string; t: Strings; photoCheck: boolean; sent?: { added: number; lost: number } }) {
  const [open, setOpen] = useState<"photo" | "email" | null>(sent && sent.added + sent.lost > 0 ? "photo" : null);
  const [photos, setPhotos] = useState(sent?.added ?? 0);
  const choice = (name: "photo" | "email", Icon: typeof Camera, label: string) => (
    <Button size="sm" data-testid={`also-${name}`} selected={open === name} aria-expanded={open === name} onClick={() => setOpen(open === name ? null : name)}>
      <Icon className="size-4" aria-hidden />
      {label}
    </Button>
  );
  return (
    <div className="print:hidden" data-testid="also">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-muted">{t.alsoTitle}:</span>
        {choice("photo", Camera, t.alsoPhoto)}
        {choice("email", Mail, t.alsoEmail)}
      </div>
      {open === "photo" && (
        <div className="mt-3 animate-fade-in">
          {!!sent?.lost && <Notice tone="warn" data-testid="draft-photos-lost" className="mb-2">{t.draftPhotosLost.replace("{count}", String(sent.lost))}</Notice>}
          {photos > 0 && <p data-testid="photo-added" role="status" className="mb-2 rounded-lg bg-ok-soft px-3 py-2 text-sm text-ok-text">{t.photosTitle}: {photos}</p>}
          <AddPhoto citizenId={citizenId} ticketId={ticketId} t={t} goesToAi={photoCheck} onAdded={() => setPhotos((n) => n + 1)} />
        </div>
      )}
      {open === "email" && <div className="mt-3 animate-fade-in"><EmailUpdates citizenId={citizenId} t={t} /></div>}
    </div>
  );
}

type Figures = { totals: { received: number | null; closed: number | null }; on_time_share: number | null };

/** The first screen once the language is known: the counter. File a complaint, or ask after one already filed. */
function Home({ t, onStart, onTrack }: { t: Strings; onStart: () => void; onTrack: (id: string) => void }) {
  const [voice, setVoice] = useState(false);
  const [number, setNumber] = useState("");
  const [figures, setFigures] = useState<Figures | null>(null);
  useEffect(() => {
    api.health().then((h) => setVoice(voiceMode(h.stt) !== null), () => {});
    // The same open figures as the public page. Left out when they cannot be read.
    fetch("/api/public/stats").then((r) => (r.ok ? r.json() : null)).then(setFigures, () => {});
  }, []);
  const id = number.trim().toUpperCase();
  const count = (n: number | null) => (n === null ? "–" : n.toLocaleString("en-IN"));
  return (
    <div className="animate-rise space-y-10 py-8 lg:py-12" data-testid="home">
      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] lg:gap-12">
        <section className="space-y-5">
          <p className={EYEBROW}>{t.counterTitle}</p>
          <h1 className="text-3xl font-bold leading-[1.15] tracking-tight text-brand-text sm:text-[2.6rem]">{t.tagline}</h1>
          <p className="max-w-md text-lg text-muted">{t.homePromise}</p>
          <div className="flex flex-wrap gap-3 pt-1">
            {voice && (
              <Button data-testid="start-voice" variant="accent" size="lg" className="flex-1 basis-52" onClick={onStart}><Mic className="size-5" aria-hidden />{t.speakComplaint}</Button>
            )}
            <Button data-testid="start-text" variant={voice ? "secondary" : "accent"} size="lg" className={`flex-1 basis-52 ${voice ? "!border-2 !border-brand !text-brand-text" : ""}`} onClick={onStart}><Keyboard className="size-5" aria-hidden />{t.typeComplaint}</Button>
          </div>
        </section>
        <form
          className="space-y-3 border border-t-4 border-line border-t-brand bg-surface p-5 shadow-card"
          onSubmit={(e) => {
            e.preventDefault();
            if (TICKET.test(id)) onTrack(id);
          }}
        >
          <label className="block font-bold text-brand-text" htmlFor="track-number">{t.trackTitle}</label>
          <input id="track-number" data-testid="track-number" className={`${INPUT} !mt-0 font-mono`} placeholder={t.trackPlaceholder} value={number} onChange={(e) => setNumber(e.target.value)} autoComplete="off" />
          <Button data-testid="track-go" type="submit" variant="primary" block disabled={!TICKET.test(id)}><Search className="size-4" aria-hidden />{t.trackGo}</Button>
          <ConsentNotice t={t} brief />
        </form>
      </div>
      {figures && (
        <section aria-labelledby="home-figures" className="space-y-3" data-testid="home-figures">
          <h2 id="home-figures" className="text-xs font-bold uppercase tracking-widest text-muted">{t.moreFigures}</h2>
          <dl className="grid gap-3 sm:grid-cols-3">
            <div className="flex flex-col-reverse bg-chrome p-5 text-white">
              <dt className="text-sm text-white/85">{t.pubReceived}</dt>
              <dd className="text-3xl font-bold tabular-nums">{count(figures.totals.received)}</dd>
            </div>
            <div className="flex flex-col-reverse border border-t-4 border-line border-t-ok-text bg-surface p-5">
              <dt className="text-sm text-muted">{t.pubClosed}</dt>
              <dd className="text-3xl font-bold tabular-nums text-ok-text">{count(figures.totals.closed)}</dd>
            </div>
            <div className="flex flex-col-reverse border border-t-4 border-line border-t-accent bg-surface p-5">
              <dt className="text-sm text-muted">{t.pubOnTime}</dt>
              <dd className="text-3xl font-bold tabular-nums text-accent-text">{figures.on_time_share === null ? "–" : percent(figures.on_time_share)}</dd>
            </div>
          </dl>
        </section>
      )}
    </div>
  );
}

/** First visit: nothing is known about the reader yet, so everything is shown in all three languages. */
function Welcome({ onChoose }: { onChoose: (code: Language) => void }) {
  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink">
    <FlagLine />
    <main className="grid flex-1 lg:grid-cols-2">
      <section className="flex flex-col justify-between gap-10 bg-chrome px-6 py-10 text-white sm:px-12 lg:py-16">
        <Brand />
        <div className="space-y-5">
          {LANGUAGES.map((l) => (
            <p key={l.code} lang={l.code} className="max-w-md text-xl font-medium leading-snug sm:text-2xl">{strings[l.code].tagline}</p>
          ))}
        </div>
      </section>
      <section className="flex flex-col justify-center gap-4 px-6 py-10 sm:px-12">
        <div className="mx-auto w-full max-w-sm space-y-4">
          <h1 className="text-sm font-medium text-muted">{LANGUAGES.map((l) => strings[l.code].chooseLanguage).join(" · ")}</h1>
          {LANGUAGES.map((l) => (
            <button
              key={l.code}
              lang={l.code}
              className={`${CARD} group flex w-full items-center justify-between px-5 py-4 text-xl font-semibold transition-colors hover:border-brand hover:bg-brand-soft`}
              data-testid={`language-${l.code}`}
              onClick={() => onChoose(l.code)}
            >
              {l.name}
              <ArrowRight className="size-5 text-faint transition-transform group-hover:translate-x-1 group-hover:text-brand-text" aria-hidden />
            </button>
          ))}
          <div className="space-y-2 pt-2">
            {LANGUAGES.map((l) => <p key={l.code} lang={l.code} className="text-xs leading-relaxed text-muted">{strings[l.code].consentNotice}</p>)}
          </div>
          <p className="flex items-center justify-between pt-4 text-sm">
            <Link className="text-brand-text underline underline-offset-2 hover:no-underline" to="/officer">{strings.en.forOfficers}</Link>
            <span className="flex items-center gap-1">
              <TextSizeSwitch label={strings.en.textSize} />
              <ThemeSwitch label={strings.en.theme} />
            </span>
          </p>
        </div>
      </section>
    </main>
    </div>
  );
}
