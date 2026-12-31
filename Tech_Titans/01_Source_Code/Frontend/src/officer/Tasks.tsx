// Extension 3 (docs/DECISIONS.md #182): the linked tasks of one grievance. Each has an owner, a deadline and a status;
// a task that waits for another cannot start; a task passed around with no progress is stopped.
import { useEffect, useState } from "react";
import { api } from "../shared/api";
import { Badge, Button, Field, INPUT, Notice, SectionTitle, type Tone } from "../ui/kit";
import { review, type Detail, type Task } from "./api";

const STATUS: Record<Task["status"], [string, Tone]> = {
  WAITING: ["Must wait", "warn"],
  READY: ["Can start now", "info"],
  IN_PROGRESS: ["In progress", "brand"],
  DONE: ["Done", "ok"],
};

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** One line under the heading: how far the work is, and what that means for the complaint. */
export function tasksSummary(tasks: Task[]): string {
  const required = tasks.filter((t) => t.required);
  const open = required.filter((t) => t.status !== "DONE");
  if (!open.length) return "Every required task is done. The complaint can now be resolved.";
  return `${required.length - open.length} of ${required.length} required tasks done. The complaint stays open until all of them are.`;
}

export function deadline(t: Task): string {
  if (t.status === "DONE") return t.completed_at ? `Done ${when(t.completed_at)}` : "Done";
  if (!t.due_at) return `${t.days} day${t.days === 1 ? "" : "s"} once it can start`;
  return `${t.overdue ? "Overdue since" : "Due"} ${when(t.due_at)}`;
}

type Form = { task: Task; kind: "progress" | "transfer" | "decide" } | { task: null; kind: "add" } | null;
type Props = { ticket: Detail; auth: string; onDone: () => Promise<void> };

export default function Tasks({ ticket, auth, onDone }: Props) {
  const tasks = ticket.tasks ?? [];
  const [departments, setDepartments] = useState<{ id: string; name: string }[]>([]);
  const [form, setForm] = useState<Form>(null);
  const [text, setText] = useState("");
  const [department, setDepartment] = useState("");
  const [days, setDays] = useState("2");
  const [waits, setWaits] = useState<number[]>([]);
  const [required, setRequired] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const closed = ["RESOLVED_PENDING_CONFIRMATION", "CLOSED", "REJECTED"].includes(ticket.status);

  useEffect(() => {
    api.departments().then((rows) => setDepartments(rows.map((d) => ({ id: String(d.department_id), name: String(d.department_name) }))), () => {});
  }, []);

  function open(next: Form) {
    setForm(next);
    setText("");
    setDepartment("");
    setWaits([]);
    setRequired(true);
    setError(null);
  }

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      setForm(null);
      await onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const act = (t: Task, action: "start" | "complete" | "progress" | "transfer" | "decide", body: { note?: string; department_id?: string } = {}) =>
    run(() => review.taskAction(auth, t.id, action, body));

  if (!tasks.length && closed) return null;
  return (
    <section className="rounded-xl border border-line p-4" data-testid="tasks">
      <div className="flex flex-wrap items-center gap-2">
        <SectionTitle>Tasks{tasks.length ? ` (${tasks.length})` : ""}</SectionTitle>
        {!closed && form?.kind !== "add" && (
          <Button size="sm" variant="ghost" className="ml-auto" data-testid="task-add" onClick={() => open({ task: null, kind: "add" })}>Add a task</Button>
        )}
      </div>
      <p className="mt-1 text-muted" data-testid="tasks-summary">
        {tasks.length ? tasksSummary(tasks) : "This complaint is one piece of work. Add tasks when it needs more than one department."}
      </p>

      {tasks.length > 0 && (
        <ul className="mt-3 space-y-2">
          {tasks.map((t) => {
            const [name, tone] = STATUS[t.status];
            return (
              <li key={t.id} className="rounded-lg border border-line bg-surface p-3" data-testid="task" data-status={t.status}>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="font-mono text-xs font-semibold text-brand-text">{t.number}</span>
                  <span className="min-w-0 flex-1 basis-40 break-words font-medium">{t.title}</span>
                  {!t.required && <Badge>Optional</Badge>}
                  <Badge tone={tone}>{name}</Badge>
                </div>
                <p className="mt-1 text-muted">
                  Owner: <span className="text-ink">{t.owner}</span> · <span className={t.overdue ? "font-semibold text-danger-text" : ""}>{deadline(t)}</span>
                </p>
                {t.depends_on.length > 0 && (
                  <p className="mt-1 text-muted" data-testid="task-waits">
                    {t.status === "WAITING" ? "Waits for" : "Came after"}: {t.depends_on.map((d) => `${d.number} ${d.title}${d.done ? " (done)" : ""}`).join("; ")}
                  </p>
                )}
                {t.note && <p className="mt-1 break-words text-muted">Note: {t.note}</p>}
                {t.stopped_at && (
                  <Notice className="mt-2" data-testid="task-stopped">
                    Hand-offs stopped {when(t.stopped_at)}: the task came back with no progress. {t.owner} is responsible now and decides who does it.
                  </Notice>
                )}
                {t.transfers.length > 0 && (
                  <details className="mt-2" data-testid="task-history">
                    <summary className="cursor-pointer text-muted">Hand-off history ({t.transfers.length})</summary>
                    <ol className="mt-1 space-y-1 border-l-2 border-line pl-3">
                      {t.transfers.map((m, i) => (
                        <li key={i} className="break-words">
                          <span className="text-faint">{when(m.ts)}</span> {m.from} → {m.to}
                          {m.outcome === "stopped" && <span className="font-semibold text-danger-text"> · refused, loop stopped</span>}
                          {m.outcome === "decided" && <span className="font-semibold text-ok-text"> · senior officer's decision</span>}
                          <span className="block text-muted">{m.reason}</span>
                        </li>
                      ))}
                    </ol>
                  </details>
                )}
                {t.status !== "DONE" && !closed && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {t.can.start && <Button size="sm" disabled={busy} data-testid="task-start" onClick={() => void act(t, "start")}>Start</Button>}
                    {t.can.complete && <Button size="sm" variant="primary" disabled={busy} data-testid="task-complete" onClick={() => void act(t, "complete")}>Mark done</Button>}
                    {t.can.progress && <Button size="sm" variant="ghost" disabled={busy} onClick={() => open({ task: t, kind: "progress" })}>Report progress</Button>}
                    {t.can.transfer && <Button size="sm" variant="ghost" disabled={busy} data-testid="task-transfer" onClick={() => open({ task: t, kind: "transfer" })}>Hand to another department</Button>}
                    {t.can.decide && <Button size="sm" variant="accent" disabled={busy} data-testid="task-decide" onClick={() => open({ task: t, kind: "decide" })}>Senior officer decides who does it</Button>}
                  </div>
                )}
                {form && form.kind !== "add" && form.task.id === t.id && (
                  <form
                    className="mt-3 animate-rise space-y-3 rounded-lg border border-line bg-canvas p-3"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void act(t, form.kind, { note: text.trim(), department_id: form.kind === "progress" ? undefined : department });
                    }}
                  >
                    {form.kind !== "progress" && (
                      <Field label={form.kind === "decide" ? "Department that will do the task" : "Hand the task to"}>
                        <select className={INPUT} required value={department} onChange={(e) => setDepartment(e.target.value)} data-testid="task-department">
                          <option value="">Choose a department</option>
                          {departments.filter((d) => form.kind === "decide" || d.id !== t.department.id).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                        </select>
                      </Field>
                    )}
                    <Field label={form.kind === "progress" ? "What was done" : "Reason"} hint="(kept in the history)">
                      <textarea className={INPUT} required rows={2} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} data-testid="task-note" />
                    </Field>
                    <div className="flex gap-2">
                      <Button size="sm" type="submit" variant="primary" disabled={busy || !text.trim()} data-testid="task-submit">
                        {form.kind === "progress" ? "Save progress" : form.kind === "decide" ? "Decide" : "Hand off"}
                      </Button>
                      <Button size="sm" type="button" variant="ghost" onClick={() => setForm(null)}>Cancel</Button>
                    </div>
                  </form>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {form?.kind === "add" && (
        <form
          className="mt-3 animate-rise space-y-3 rounded-lg border border-line bg-canvas p-3"
          data-testid="task-form"
          onSubmit={(e) => {
            e.preventDefault();
            void run(() => review.addTask(auth, { ticket_id: ticket.ticket_id, title: text.trim(), department_id: department, days: Number(days), depends_on: waits, required }));
          }}
        >
          <Field label="What has to be done">
            <input className={INPUT} required minLength={3} maxLength={200} value={text} onChange={(e) => setText(e.target.value)} data-testid="task-title" placeholder="Repair the burst pipe" />
          </Field>
          <div className="grid gap-3 sm:grid-cols-[1fr_8rem]">
            <Field label="Owner">
              <select className={INPUT} required value={department} onChange={(e) => setDepartment(e.target.value)} data-testid="task-owner">
                <option value="">Choose a department</option>
                {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </Field>
            <Field label="Days allowed">
              <input className={INPUT} type="number" min={1} max={365} required value={days} onChange={(e) => setDays(e.target.value)} data-testid="task-days" />
            </Field>
          </div>
          {tasks.length > 0 && (
            <fieldset>
              <legend className="font-medium text-muted">Must wait for <span className="font-normal text-faint">(leave empty if it can start now)</span></legend>
              {tasks.map((t) => (
                <label key={t.id} className="mt-1 flex items-start gap-2">
                  <input type="checkbox" className="mt-1" checked={waits.includes(t.id)} data-testid={`task-wait-${t.id}`}
                    onChange={(e) => setWaits((w) => (e.target.checked ? [...w, t.id] : w.filter((id) => id !== t.id)))} />
                  <span><span className="font-mono text-xs">{t.number}</span> {t.title}</span>
                </label>
              ))}
            </fieldset>
          )}
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={required} onChange={(e) => setRequired(e.target.checked)} />
            <span>Required: the complaint cannot be resolved before this is done</span>
          </label>
          <div className="flex gap-2">
            <Button size="sm" type="submit" variant="primary" disabled={busy || !text.trim() || !department} data-testid="task-save">Add task</Button>
            <Button size="sm" type="button" variant="ghost" onClick={() => setForm(null)}>Cancel</Button>
          </div>
        </form>
      )}
      {error && <Notice className="mt-3" data-testid="task-error">{error}</Notice>}
    </section>
  );
}
