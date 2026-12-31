import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError } from "../shared/api";
import { Button, Notice } from "../ui/kit";
import AuthFrame, { BOX, PasswordBox, Row, TEXT_LINK, useAuthLanguage } from "./AuthFrame";
import { authApi, authStorage, isValidEmail, type Gender, type Profession, type SessionResponse } from "./authApi";

const PROFESSIONS: Profession[] = ["student", "farmer", "teacher"];
const GENDERS: Gender[] = ["male", "female", "other", "prefer_not_to_say"];

export default function Register() {
  const navigate = useNavigate();
  const { language, t, choose } = useAuthLanguage();
  const [fullName, setFullName] = useState("");
  const [profession, setProfession] = useState<Profession | "">("");
  const [gender, setGender] = useState<Gender | "">("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [consent, setConsent] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Whether the server asks for an email code after this form. Off until a mail server is set up (docs/DECISIONS.md #177).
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

    const trimmedName = fullName.trim();
    const trimmedEmail = email.trim().toLowerCase();

    if (trimmedName.length < 2) {
      setError(t.authErrName);
      return;
    }
    if (!profession) {
      setError(t.authErrProfession);
      return;
    }
    if (!gender) {
      setError(t.authErrGender);
      return;
    }
    if (!isValidEmail(trimmedEmail)) {
      setError(t.emailInvalid);
      return;
    }
    if (password.length < 8) {
      setError(t.authErrShort);
      return;
    }
    if (password !== confirmPassword) {
      setError(t.authErrMismatch);
      return;
    }
    if (!consent) {
      setError(t.authErrConsent);
      return;
    }

    setBusy(true);
    try {
      const res = await authApi.register({
        full_name: trimmedName,
        profession,
        gender,
        email: trimmedEmail,
        password,
        preferred_language: language,
        consent: true,
      });
      if (res.verified && res.token) {
        authStorage.saveSession(res as SessionResponse);
        navigate("/citizen", { replace: true });
        return;
      }
      navigate(`/verify?email=${encodeURIComponent(res.email)}`, {
        state: {
          email: res.email,
          delivery: res.delivery,
          demoCode: res.demo_code,
          expiresInSeconds: res.expires_in_seconds,
        },
      });
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError(t.authErrRegister);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthFrame language={language} t={t} choose={choose} title={t.authRegisterTitle} intro={codeStep ? t.authRegisterText : t.authRegisterTextNoCode} back="/welcome" wide>
      <form className="space-y-4" onSubmit={handleSubmit} noValidate>
        <Row id="register-name" label={t.authName}>
          <input
            id="register-name"
            type="text"
            autoComplete="name"
            className={BOX}
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            required
          />
        </Row>

        <div className="grid gap-4 sm:grid-cols-2">
          <Row id="register-profession" label={t.authProfession}>
            <select
              id="register-profession"
              className={BOX}
              value={profession}
              onChange={(e) => setProfession(e.target.value as Profession | "")}
              required
            >
              <option value="">{t.authChoose}</option>
              {PROFESSIONS.map((value) => (
                <option key={value} value={value}>{t[`authProf_${value}`]}</option>
              ))}
            </select>
          </Row>

          <Row id="register-gender" label={t.authGender}>
            <select
              id="register-gender"
              className={BOX}
              value={gender}
              onChange={(e) => setGender(e.target.value as Gender | "")}
              required
            >
              <option value="">{t.authChoose}</option>
              {GENDERS.map((value) => (
                <option key={value} value={value}>{t[`authGender_${value}`]}</option>
              ))}
            </select>
          </Row>
        </div>

        <Row id="register-email" label={t.authEmail}>
          <input
            id="register-email"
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

        <div className="grid gap-4 sm:grid-cols-2">
          <Row id="register-password" label={t.authPassword} hint={t.authPasswordHint}>
            <PasswordBox
              t={t}
              id="register-password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              shown={showPassword}
              onToggle={() => setShowPassword((prev) => !prev)}
              required
            />
          </Row>

          <Row id="register-confirm-password" label={t.authConfirm}>
            <PasswordBox
              t={t}
              id="register-confirm-password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              shown={showPassword}
              required
            />
          </Row>
        </div>

        <label className="flex items-start gap-3 rounded-lg bg-raised px-3 py-3 text-sm leading-relaxed text-muted">
          <input
            type="checkbox"
            className="mt-1 size-4 shrink-0 accent-[var(--accent)]"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            data-testid="register-consent"
          />
          <span>{t.authConsent}</span>
        </label>

        {error && <Notice data-testid="auth-error">{error}</Notice>}

        <Button type="submit" variant="accent" size="lg" block busy={busy} disabled={busy} data-testid="register-submit">
          {busy ? t.authRegistering : codeStep ? t.authRegisterSubmit : t.authRegisterCta}
        </Button>
      </form>

      <p className="mt-6 border-t border-line pt-4 text-sm text-muted">
        {t.authHaveAccount} <Link to="/login" className={TEXT_LINK}>{t.signIn}</Link>
      </p>
    </AuthFrame>
  );
}
