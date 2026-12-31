import { ArrowLeft, Eye, EyeOff } from "lucide-react";
import { useState, type InputHTMLAttributes, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { storage } from "../citizen/storage";
import { LANGUAGES, strings, type Language, type Strings } from "../shared/i18n";
import { Brand, FlagLine, FOOT_LINK, Masthead, SiteFooter, TopStrip } from "../ui/Frame";
import { CARD, INPUT, TextSizeSwitch, ThemeSwitch } from "../ui/kit";

// The account pages (welcome, register, sign in, verify) inside the same public-service frame as the rest of the
// site, in the reader's language (docs/DECISIONS.md #174, #175).

/** The language chosen on the citizen pages, or English for a first visit. Changing it here changes it there too. */
export function useAuthLanguage() {
  const [language, setLanguage] = useState<Language>(() => storage.language() ?? "en");
  const choose = (code: Language) => {
    storage.setLanguage(code);
    setLanguage(code);
  };
  return { language, t: strings[language], choose };
}

export const EYEBROW = "text-xs font-bold uppercase tracking-widest text-accent-text";
export const TEXT_LINK = "font-medium text-brand-text underline underline-offset-2 hover:no-underline";
/** A text box without the top margin that `INPUT` carries, for boxes that sit inside their own wrapper. */
export const BOX = INPUT.replace("mt-1 ", "");
const LINK_BUTTON = "inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-lg px-5 text-base font-medium transition-colors";
export const LINK_ACCENT = `${LINK_BUTTON} bg-accent text-on-accent shadow-sm hover:bg-accent-hover`;
export const LINK_SECONDARY = `${LINK_BUTTON} border border-line-strong bg-surface text-ink hover:bg-raised`;

type FrameProps = {
  language: Language;
  t: Strings;
  choose: (code: Language) => void;
  title: string;
  intro: string;
  /** Where the "Back" link above the card goes. */
  back?: string;
  wide?: boolean;
  children: ReactNode;
};

export default function AuthFrame({ language, t, choose, title, intro, back, wide, children }: FrameProps) {
  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink" lang={language}>
      <header>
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
          </div>
        </TopStrip>
        <FlagLine />
        <Masthead brand={<Link to="/" aria-label={t.navHome}><Brand subtitle={t.govSubtitle} /></Link>} />
      </header>
      <main id="main" className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 sm:py-12">
        <div className={`mx-auto w-full ${wide ? "max-w-xl" : "max-w-md"}`}>
          {back && (
            <Link to={back} className="mb-3 inline-flex items-center gap-1 text-sm text-muted hover:text-ink" data-testid="auth-back">
              <ArrowLeft className="size-4" aria-hidden />
              {t.authBack}
            </Link>
          )}
          <section className={`${CARD} border-t-4 border-t-brand p-6 sm:p-8`} data-testid="auth-card">
            <p className={EYEBROW}>{t.authEyebrow}</p>
            <h1 className="mt-2 text-2xl font-bold text-brand-text">{title}</h1>
            <p className="mt-2 text-sm leading-relaxed text-muted">{intro}</p>
            <div className="mt-6">{children}</div>
          </section>
        </div>
      </main>
      <SiteFooter>
        <p className="flex flex-wrap gap-x-5 gap-y-1">
          <Link to="/" className={FOOT_LINK}>{t.navHome}</Link>
          <Link to="/officer" className={FOOT_LINK}>{t.forOfficers}</Link>
        </p>
      </SiteFooter>
    </div>
  );
}

/** A labelled form row. The label points at the box by id, so a button inside the row is not part of the label. */
export function Row({ id, label, hint, children }: { id: string; label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="text-sm">
      <label htmlFor={id} className="font-medium text-muted">{label}</label>
      <div className="mt-1">{children}</div>
      {hint && <p className="mt-1 text-xs text-faint">{hint}</p>}
    </div>
  );
}

/** A password box with a show or hide button. */
export function PasswordBox({ t, shown, onToggle, ...rest }: { t: Strings; shown: boolean; onToggle?: () => void } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <div className="relative">
      <input {...rest} type={shown ? "text" : "password"} className={`${BOX} ${onToggle ? "pr-11" : ""}`} />
      {onToggle && (
        <button
          type="button"
          className="absolute inset-y-0 right-0 grid w-10 place-items-center rounded-r-lg text-muted hover:text-ink"
          aria-label={shown ? t.authHidePassword : t.authShowPassword}
          title={shown ? t.authHidePassword : t.authShowPassword}
          onClick={onToggle}
        >
          {shown ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
        </button>
      )}
    </div>
  );
}
