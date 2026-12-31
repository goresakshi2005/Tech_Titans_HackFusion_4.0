import { ImageOff } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import type { Photo } from "../shared/api";

/** A private photo: fetched with the viewer's own credentials and shown from memory. */
export function PrivateImage({ load, alt }: { load: () => Promise<Blob>; alt: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let made: string | null = null;
    let live = true;
    load().then(
      (blob) => {
        if (!live) return;
        made = URL.createObjectURL(blob);
        setUrl(made);
      },
      () => live && setFailed(true),
    );
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one photo per mounted image; the parent keys it by id
  }, []);
  if (failed) return <span className="grid aspect-[4/3] w-full place-items-center rounded-lg bg-raised text-faint"><ImageOff className="size-6" aria-label={alt} /></span>;
  if (!url) return <span className="block aspect-[4/3] w-full animate-pulse rounded-lg bg-raised" aria-hidden />;
  // The whole picture, never cropped: a GPS photo carries its place and time in a band under it (docs/DECISIONS.md #198).
  return <a href={url} target="_blank" rel="noreferrer"><img src={url} alt={alt} className="w-full rounded-lg border border-line" /></a>;
}

type Props = {
  photos: Photo[];
  load: (id: number) => Promise<Blob>;
  labels: { before: string; after: string; none: string; dispute?: string };
  /** Shown under each photo, e.g. the officer's map button. */
  under?: (photo: Photo) => ReactNode;
};

/** Before (from the citizen) and after (from the office), side by side. */
export default function BeforeAfter({ photos, load, labels, under }: Props) {
  const column = (kind: Photo["kind"], title: string) => {
    const mine = photos.filter((p) => p.kind === kind);
    return (
      <div className="min-w-0 space-y-2" data-testid={`photos-${kind}`}>
        <h4 className="text-xs font-semibold uppercase tracking-wide text-muted">{title}</h4>
        {mine.length === 0 && <p className="rounded-lg border border-dashed border-line-strong px-3 py-2.5 text-xs text-faint">{labels.none}</p>}
        {mine.map((p) => <div key={p.id} className="space-y-1.5"><PrivateImage load={() => load(p.id)} alt={title} />{under?.(p)}</div>)}
      </div>
    );
  };
  const disputed = photos.some((p) => p.kind === "citizen_dispute");
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 items-start gap-3">{column("citizen_before", labels.before)}{column("officer_after", labels.after)}</div>
      {disputed && <div className="grid grid-cols-2 items-start gap-3">{column("citizen_dispute", labels.dispute ?? "Sent with the dispute")}</div>}
    </div>
  );
}
