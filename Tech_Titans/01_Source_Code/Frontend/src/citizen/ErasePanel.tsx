import { Eraser } from "lucide-react";
import { useState } from "react";
import { api } from "../shared/api";
import type { Strings } from "../shared/i18n";
import { Button, CARD, Notice } from "../ui/kit";

type Props = { citizenId: string; t: Strings; onErased: () => void };

/** Two steps, because it cannot be undone. The complaints themselves stay and can still be followed. */
export default function ErasePanel({ citizenId, t, onErased }: Props) {
  const [state, setState] = useState<"idle" | "asking" | "busy" | "done" | "failed">("idle");

  async function erase() {
    setState("busy");
    try {
      await api.erase(citizenId);
      setState("done");
      onErased();
    } catch {
      setState("failed");
    }
  }

  return (
    <section className={`${CARD} mt-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 p-4 text-sm`} data-testid="erase-panel">
      <div className="min-w-0 flex-1 basis-72">
        <h3 className="font-semibold">{t.eraseTitle}</h3>
        <p className="mt-0.5 text-muted">{t.eraseExplain}</p>
      </div>
      {state === "done" ? (
        <Notice tone="ok" role="status" data-testid="erase-done">{t.eraseDone}</Notice>
      ) : state === "idle" || state === "failed" ? (
        <Button data-testid="erase" onClick={() => setState("asking")}><Eraser className="size-4" aria-hidden />{t.eraseButton}</Button>
      ) : (
        <div className="flex flex-wrap gap-3">
          <Button data-testid="erase-confirm" variant="danger" busy={state === "busy"} disabled={state === "busy"} onClick={() => void erase()}>{state === "busy" ? t.erasing : t.eraseConfirm}</Button>
          <Button variant="ghost" disabled={state === "busy"} onClick={() => setState("idle")}>{t.cancel}</Button>
        </div>
      )}
      {state === "failed" && <Notice className="w-full">{t.eraseFailed}</Notice>}
    </section>
  );
}
