import { useRef, useState } from "react";
import { api, ApiError, type MessageReply } from "../shared/api";
import type { Language, Strings } from "../shared/i18n";

type Session = { citizenId: string; sessionId: string };
export type IntakeError = keyof Pick<Strings, "tooMany" | "voiceUnclear" | "voiceFailed" | "errorNetwork" | "errorConfirm">;

/** The same intake endpoints as the web chat, for the other channels. `identity` says who is speaking:
 * the kiosk makes a new person each time, the simulated WhatsApp chat keeps one per phone number. */
export function useIntake(language: Language, identity: () => Promise<string>) {
  const session = useRef<Session | null>(null);
  const [reply, setReply] = useState<MessageReply | null>(null);
  const [heard, setHeard] = useState<string | null>(null); // an unsure transcript the person should check
  const [busy, setBusy] = useState<"message" | "voice" | "confirm" | null>(null);
  const [error, setError] = useState<IntakeError | null>(null);

  async function open(): Promise<Session> {
    if (session.current) return session.current;
    const citizenId = await identity();
    const { session_id } = await api.createSession(citizenId, language);
    return (session.current = { citizenId, sessionId: session_id });
  }

  async function run<T>(kind: "message" | "voice" | "confirm", fallback: IntakeError, task: (s: Session) => Promise<T>): Promise<T | null> {
    if (busy) return null;
    setBusy(kind);
    setError(null);
    try {
      return await task(await open());
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      setError(status === 429 ? "tooMany" : kind === "voice" && status === 422 ? "voiceUnclear" : fallback);
      return null;
    } finally {
      setBusy(null);
    }
  }

  return {
    reply, heard, busy, error,
    citizenId: () => session.current?.citizenId ?? null,
    say: (text: string) =>
      run("message", "errorNetwork", async (s) => {
        const r = await api.sendMessage(s.citizenId, s.sessionId, text, heard !== null ? "voice" : "text");
        setHeard(null);
        setReply(r);
        return r;
      }),
    sayRecording: (recording: Blob) =>
      run("voice", "voiceFailed", async (s) => {
        const r = await api.sendRecording(s.citizenId, s.sessionId, recording);
        if (r.needs_transcript_check) {
          setHeard(r.transcript);
          return r;
        }
        setReply(r);
        return r;
      }),
    confirm: () =>
      run("confirm", "errorConfirm", async (s) => {
        if (!reply) throw new Error("no draft");
        const { category_guess, taluka, locality, urgency, language: spoken } = reply.draft;
        const ticket = await api.confirm(s.citizenId, s.sessionId, { category_guess, taluka, locality, urgency, language: spoken });
        return { ...ticket, citizenId: s.citizenId };
      }),
    /** Text the browser's own speech recognition heard: shown for checking, then sent like any spoken message. */
    heardInBrowser: (text: string) => {
      setError(null);
      setHeard(text);
    },
    problem: (kind: IntakeError) => setError(kind),
    /** Forget the conversation: the next message starts a new one. */
    reset: () => {
      session.current = null;
      setReply(null);
      setHeard(null);
      setError(null);
    },
  };
}
