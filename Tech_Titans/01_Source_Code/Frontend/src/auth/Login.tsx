import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ApiError } from "../shared/api";
import { Button, Notice } from "../ui/kit";
import AuthFrame, { BOX, PasswordBox, Row, TEXT_LINK, useAuthLanguage } from "./AuthFrame";
import { authApi, authStorage, isValidEmail } from "./authApi";

type LocationState = {
  from?: string;
};

export default function Login() {
  const navigate = useNavigate();
  const location = useLocation();
  const { language, t, choose } = useAuthLanguage();
  const from = (location.state as LocationState | null)?.from ?? "/citizen";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [busy, setBusy] = useState(false);
  // The "have a code?" line shows only while the server asks new accounts for an email code (docs/DECISIONS.md #177).
  const [codeStep, setCodeStep] = useState(false);

  useEffect(() => {
    let cancelled = false;
    authApi.config().then((c) => !cancelled && setCodeStep(c.email_verification)).catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNeedsVerification(false);

    const trimmedEmail = email.trim().toLowerCase();
    if (!isValidEmail(trimmedEmail)) {
      setError(t.emailInvalid);
      return;
    }
    if (!password) {
      setError(t.authErrPassword);
      return;
    }

    setBusy(true);
    try {
      const session = await authApi.login(trimmedEmail, password);
      authStorage.saveSession(session);
      navigate(from, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 403) {
          setNeedsVerification(true);
        }
        setError(err.message);
      } else {
        setError(t.authErrSignIn);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthFrame language={language} t={t} choose={choose} title={t.signIn} intro={t.authSignInText} back="/welcome">
      <form className="space-y-4" onSubmit={handleSubmit} noValidate>
        <Row id="login-email" label={t.authEmail}>
          <input
            id="login-email"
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

        <Row id="login-password" label={t.authPassword}>
          <PasswordBox
            t={t}
            id="login-password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            shown={showPassword}
            onToggle={() => setShowPassword((prev) => !prev)}
            required
          />
        </Row>

        {error && (
          <Notice data-testid="auth-error">
            {error}
            {needsVerification && (
              <Link to={`/verify?email=${encodeURIComponent(email.trim().toLowerCase())}`} className="mt-1 block font-semibold underline underline-offset-2">
                {t.authVerifyTitle}
              </Link>
            )}
          </Notice>
        )}

        <Button type="submit" variant="accent" size="lg" block busy={busy} disabled={busy} data-testid="login-submit">
          {busy ? t.authSigningIn : t.signIn}
        </Button>
      </form>

      <div className="mt-6 space-y-1 border-t border-line pt-4 text-sm text-muted">
        <p>{t.authNoAccount} <Link to="/register" className={TEXT_LINK}>{t.authRegisterCta}</Link></p>
        {codeStep && <p data-testid="have-code">{t.authHaveCode} <Link to="/verify" className={TEXT_LINK}>{t.authVerifyTitle}</Link></p>}
      </div>
    </AuthFrame>
  );
}
