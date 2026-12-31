import { ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../shared/api";
import type { Strings } from "../shared/i18n";

type Current = { version: string | null; photoCheck: boolean };
let current: Promise<Current> | null = null;
const notice = () => (current ??= api.consentVersion().then((c) => ({ version: c.version, photoCheck: c.photo_check === true }), () => ({ version: null, photoCheck: false })));

/** Whether photos of ordinary complaints may be compared by the AI (the server's PHOTO_CHECK_ENABLED). */
export function usePhotoCheck() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let live = true;
    void notice().then((c) => live && setOn(c.photoCheck));
    return () => {
      live = false;
    };
  }, []);
  return on;
}

/** What is stored and why, with the version of the notice (docs/DECISIONS.md #137). Shown before anything is filed.
 * `brief` keeps one sentence in view and the whole notice one press away, for a screen that has other work to do. */
export default function ConsentNotice({ t, brief }: { t: Strings; brief?: boolean }) {
  const [v, setV] = useState<string | null>(null);
  const photoCheck = usePhotoCheck();
  useEffect(() => {
    let live = true;
    void notice().then((value) => live && setV(value.version));
    return () => {
      live = false;
    };
  }, []);
  const full = (
    <>
      {t.consentNotice}
      {photoCheck && <> {t.consentPhotoAi}</>}
      {v && <span className="mt-1 block text-xs text-faint" data-testid="consent-version">{t.consentVersion.replace("{v}", v)}</span>}
    </>
  );
  if (brief)
    return (
      <aside data-testid="consent" className="flex items-start gap-2.5 text-sm text-muted">
        <ShieldCheck className="mt-0.5 size-4 shrink-0 text-brand-text" aria-hidden />
        <div className="min-w-0">
          <p>{t.consentShort}</p>
          <details className="mt-1">
            <summary className="w-fit text-brand-text underline underline-offset-2 hover:no-underline">{t.consentMore}</summary>
            <p className="mt-1.5">{full}</p>
          </details>
        </div>
      </aside>
    );
  return (
    <aside data-testid="consent" className="flex items-start gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm text-muted">
      <ShieldCheck className="mt-0.5 size-5 shrink-0 text-brand-text" aria-hidden />
      <p>{full}</p>
    </aside>
  );
}
