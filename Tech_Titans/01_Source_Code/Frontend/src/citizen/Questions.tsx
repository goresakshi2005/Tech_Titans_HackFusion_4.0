import { useState, type FormEvent } from "react";
import { api, type Answer, type Question } from "../shared/api";
import type { Strings } from "../shared/i18n";
import { Button, CARD, INPUT, Notice } from "../ui/kit";

// Extra questions the active policy asks for a complaint that is already filed (docs/DECISIONS.md #179). The
// citizen answers here, on the same complaint: nothing is filed again. The questions come from the policy data.

type Props = { citizenId: string; ticketId: string; questions: Question[]; t: Strings; onSaved: () => void };

/** What the form holds for one question, as text, turned into the type the policy asks for. Null while unanswered. */
export function typed(question: Question, raw: string): Answer | null {
  const text = raw.trim();
  if (!text) return null;
  if (question.type === "integer") return /^-?\d+$/.test(text) ? Number(text) : null;
  if (question.type === "boolean") return text === "true" ? true : text === "false" ? false : null;
  return text;
}

export default function Questions({ citizenId, ticketId, questions, t, onSaved }: Props) {
  const [raw, setRaw] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [saved, setSaved] = useState(false);
  const answers = Object.fromEntries(questions.map((q) => [q.field_id, typed(q, raw[q.field_id] ?? "")]).filter(([, v]) => v !== null)) as Record<string, Answer>;
  const set = (id: string, value: string) => { setRaw({ ...raw, [id]: value }); setFailed(false); };

  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.answer(citizenId, ticketId, answers);
      setSaved(true);
      setRaw({});
      onSaved();
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  return (
    <section className={`${CARD} border-l-4 border-l-accent p-4`} data-testid="questions">
      <h3 className="font-semibold">{t.moreDetailsTitle}</h3>
      <p className="mt-1 text-sm text-muted">{t.moreDetailsText}</p>
      <form onSubmit={send} className="mt-3 space-y-3">
        {questions.map((q) => {
          const id = `q-${q.field_id}`;
          const value = raw[q.field_id] ?? "";
          return (
            <div key={q.field_id}>
              <label htmlFor={id} className="block text-sm font-medium">{q.prompt}</label>
              {q.type === "enum" || q.type === "boolean" ? (
                <select id={id} className={INPUT} value={value} onChange={(e) => set(q.field_id, e.target.value)}>
                  <option value="">{t.moreDetailsChoose}</option>
                  {q.type === "boolean"
                    ? [["true", t.moreDetailsYes], ["false", t.moreDetailsNo]].map(([v, text]) => <option key={v} value={v}>{text}</option>)
                    : q.choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}
                </select>
              ) : q.type === "integer" ? (
                <>
                  <input id={id} type="number" inputMode="numeric" step={1} min={q.min ?? undefined} max={q.max ?? undefined} className={INPUT} value={value} onChange={(e) => set(q.field_id, e.target.value)} />
                  {q.min !== null && q.max !== null && <p className="mt-1 text-xs text-muted">{t.moreDetailsRange.replace("{min}", String(q.min)).replace("{max}", String(q.max))}</p>}
                </>
              ) : (
                <input id={id} type="text" maxLength={200} className={INPUT} value={value} onChange={(e) => set(q.field_id, e.target.value)} />
              )}
            </div>
          );
        })}
        {failed && <Notice>{t.moreDetailsCheck}</Notice>}
        <Button type="submit" variant="accent" busy={busy} disabled={busy || Object.keys(answers).length === 0}>{t.moreDetailsSend}</Button>
      </form>
      {saved && <Notice tone="ok" role="status" className="mt-3">{t.moreDetailsSaved}</Notice>}
    </section>
  );
}
