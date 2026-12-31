import { Mail } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type EmailUpdates as State } from "../shared/api";
import type { Strings } from "../shared/i18n";
import { Button, CARD, INPUT, Notice } from "../ui/kit";

type Props = { citizenId: string; t: Strings; className?: string };

/** The same rule the server applies; the server decides. */
export const looksLikeEmail = (value: string) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value.trim()) && value.trim().length <= 200;

/** Optional: where status updates go besides the app. The app only ever holds the address with its name hidden. */
export default function EmailUpdates({ citizenId, t, className = "" }: Props) {
  const [state, setState] = useState<State | null>(null);
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.emailUpdates(citizenId).then(setState, () => {}); // not shown if it cannot be read (an erased id, or offline)
  }, [citizenId]);

  async function save(email: string | null) {
    if (email !== null && !looksLikeEmail(email)) return setError(t.emailInvalid);
    setBusy(true);
    setError(null);
    try {
      setState(await api.setEmailUpdates(citizenId, email === null ? null : email.trim()));
      setEditing(false);
      setText("");
    } catch {
      setError(t.emailFailed);
    }
    setBusy(false);
  }

  if (!state) return null;
  const form = editing || !state.email;
  return (
    <section className={`${CARD} p-4 text-left text-sm ${className}`} data-testid="email-updates">
      <h3 className="flex items-center gap-2 font-semibold"><Mail className="size-4 text-brand" aria-hidden />{t.emailTitle}</h3>
      <p className="mt-0.5 text-muted">{t.emailExplain}</p>
      {form ? (
        <form className="mt-3 flex flex-wrap gap-2" noValidate onSubmit={(e) => { e.preventDefault(); void save(text); }}>
          <input
            type="email" inputMode="email" autoComplete="email" data-testid="email-input" aria-label={t.emailTitle}
            className={`${INPUT} !mt-0 min-w-0 flex-1 basis-56`} placeholder={t.emailPlaceholder} maxLength={200}
            value={text} onChange={(e) => setText(e.target.value)}
          />
          <Button type="submit" variant="primary" data-testid="email-save" busy={busy} disabled={busy || !text.trim()}>{t.emailSave}</Button>
          {editing && <Button variant="ghost" disabled={busy} onClick={() => { setEditing(false); setError(null); }}>{t.cancel}</Button>}
        </form>
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <p className="min-w-0 flex-1 basis-56 break-all font-medium" data-testid="email-on" role="status">{t.emailOn.replace("{email}", state.email ?? "")}</p>
          <Button size="sm" data-testid="email-change" disabled={busy} onClick={() => setEditing(true)}>{t.emailChange}</Button>
          <Button size="sm" variant="ghost" data-testid="email-remove" disabled={busy} onClick={() => void save(null)}>{t.emailRemove}</Button>
        </div>
      )}
      {error && <Notice className="mt-2">{error}</Notice>}
      {state.delivery === "simulated" && <p className="mt-2 text-xs text-faint" data-testid="email-simulated">{t.emailSimulated}</p>}
    </section>
  );
}
