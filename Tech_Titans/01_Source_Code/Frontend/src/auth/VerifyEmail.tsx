import { useEffect, useRef, useState, type ClipboardEvent, type FormEvent, type KeyboardEvent } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError } from "../shared/api";
import { Button, Notice } from "../ui/kit";
import AuthFrame, { BOX, Row, TEXT_LINK, useAuthLanguage } from "./AuthFrame";
import { authApi, authStorage, isValidEmail } from "./authApi";

type VerifyRouteState = {
  email?: string;
  delivery?: "real" | "simulated";
  demoCode?: string;
  expiresInSeconds?: number;
};

const RESEND_COOLDOWN_SECONDS = 60;

export default function VerifyEmail() {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const { language, t, choose } = useAuthLanguage();
  const routeState = (location.state as VerifyRouteState | null) ?? null;

  const [email, setEmail] = useState(
    (routeState?.email ?? searchParams.get("email") ?? "").trim().toLowerCase(),
  );
  const [digits, setDigits] = useState<string[]>(["", "", "", "", "", ""]);
  const [demoCode, setDemoCode] = useState<string | undefined>(routeState?.demoCode);
  const [delivery, setDelivery] = useState<"real" | "simulated" | undefined>(routeState?.delivery);
  const [cooldown, setCooldown] = useState(routeState?.email ? RESEND_COOLDOWN_SECONDS : 0);
  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const inputRefs = useRef<Array<HTMLInputElement | null>>([]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldown]);

  const code = digits.join("");

  function updateDigit(index: number, raw: string) {
    const cleaned = raw.replace(/\D/g, "");
    if (!cleaned) {
      setDigits((prev) => prev.map((d, i) => (i === index ? "" : d)));
      return;
    }
    const nextDigits = [...digits];
    let cursor = index;
    for (const ch of cleaned) {
      if (cursor >= 6) break;
      nextDigits[cursor] = ch;
      cursor += 1;
    }
    setDigits(nextDigits);
    inputRefs.current[Math.min(cursor, 5)]?.focus();
  }

  function handleKeyDown(index: number, e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Backspace" && !digits[index] && index > 0) {
      inputRefs.current[index - 1]?.focus();
    } else if (e.key === "ArrowLeft" && index > 0) {
      inputRefs.current[index - 1]?.focus();
    } else if (e.key === "ArrowRight" && index < 5) {
      inputRefs.current[index + 1]?.focus();
    }
  }

  function handlePaste(e: ClipboardEvent<HTMLDivElement>) {
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 6);
    if (!pasted) return;
    e.preventDefault();
    const next = ["", "", "", "", "", ""];
    for (let i = 0; i < pasted.length; i += 1) {
      next[i] = pasted[i];
    }
    setDigits(next);
    inputRefs.current[Math.min(pasted.length, 5)]?.focus();
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);

    const normalizedEmail = email.trim().toLowerCase();
    if (!isValidEmail(normalizedEmail)) {
      setError(t.emailInvalid);
      return;
    }
    if (!/^\d{6}$/.test(code)) {
      setError(t.authErrCode);
      return;
    }

    setBusy(true);
    try {
      const session = await authApi.verify(normalizedEmail, code);
      authStorage.saveSession(session);
      navigate("/citizen", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError(t.authErrVerify);
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleResend() {
    setError(null);
    setMessage(null);

    const normalizedEmail = email.trim().toLowerCase();
    if (!isValidEmail(normalizedEmail)) {
      setError(t.emailInvalid);
      return;
    }

    setResending(true);
    try {
      const res = await authApi.resendCode(normalizedEmail);
      setDelivery(res.delivery);
      setDemoCode(res.demo_code);
      setDigits(["", "", "", "", "", ""]);
      setCooldown(RESEND_COOLDOWN_SECONDS);
      setMessage(res.delivery === "real" ? t.authResentReal : t.authResentDemo);
      inputRefs.current[0]?.focus();
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError(t.authErrResend);
      }
    } finally {
      setResending(false);
    }
  }

  return (
    <AuthFrame language={language} t={t} choose={choose} title={t.authVerifyTitle} intro={t.authVerifyText} back="/login">
      {demoCode && delivery !== "real" && (
        <Notice tone="info" role="status" className="mb-4">
          {t.authDemoCode}
          <span className="mt-1 block font-mono text-2xl font-bold tracking-[0.3em]" data-testid="demo-code">{demoCode}</span>
        </Notice>
      )}

      {delivery === "real" && email && (
        <Notice tone="ok" role="status" className="mb-4">{t.authCodeSent.replace("{email}", email)}</Notice>
      )}

      <form className="space-y-4" onSubmit={handleSubmit} noValidate>
        <Row id="verify-email" label={t.authEmail}>
          <input
            id="verify-email"
            type="email"
            inputMode="email"
            autoComplete="email"
            className={BOX}
            placeholder={t.emailPlaceholder}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </Row>

        <Row id="otp-0" label={t.authCode}>
          <div className="flex gap-2" onPaste={handlePaste}>
            {digits.map((digit, index) => (
              <input
                key={index}
                id={`otp-${index}`}
                ref={(el) => {
                  inputRefs.current[index] = el;
                }}
                type="text"
                inputMode="numeric"
                autoComplete={index === 0 ? "one-time-code" : "off"}
                maxLength={6}
                aria-label={t.authDigit.replace("{n}", String(index + 1))}
                className="h-12 w-full min-w-0 rounded-lg border border-line-strong bg-surface text-center font-mono text-xl font-semibold text-ink"
                value={digit}
                onChange={(e) => updateDigit(index, e.target.value)}
                onKeyDown={(e) => handleKeyDown(index, e)}
              />
            ))}
          </div>
        </Row>

        {error && <Notice data-testid="auth-error">{error}</Notice>}
        {message && <Notice tone="ok" role="status">{message}</Notice>}

        <Button type="submit" variant="accent" size="lg" block busy={busy} disabled={busy} data-testid="verify-submit">
          {busy ? t.authVerifying : t.authVerifySubmit}
        </Button>

        <Button block onClick={handleResend} disabled={resending || cooldown > 0} data-testid="verify-resend">
          {resending ? t.authResending : cooldown > 0 ? t.authResendIn.replace("{seconds}", String(cooldown)) : t.authResend}
        </Button>
      </form>

      <p className="mt-6 border-t border-line pt-4 text-sm text-muted">
        {t.authNoAccount} <Link to="/register" className={TEXT_LINK}>{t.authRegisterCta}</Link>
      </p>
    </AuthFrame>
  );
}
