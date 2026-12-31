import { Link } from "react-router-dom";
import { LANGUAGES } from "../shared/i18n";
import background from "../assets/welcome-bg.jpg";
import { useAuthLanguage } from "./AuthFrame";
import { authStorage } from "./authApi";

// The first page of the site: the way in. Filing and following complaints on the website needs a signed-in account
// (docs/DECISIONS.md #175). It is a card over a picture, the same in the light and dark themes, so its colours are
// fixed here and do not come from the theme (docs/DECISIONS.md #176).
const BUTTON = "flex min-h-14 w-full items-center justify-center rounded-lg px-5 text-center text-base font-bold text-white shadow-sm transition-colors";

export default function WelcomePage() {
  const { language, t, choose } = useAuthLanguage();
  const signedIn = Boolean(authStorage.token());

  return (
    <main lang={language} className="relative min-h-screen bg-[#dbe9fb] bg-cover bg-center" style={{ backgroundImage: `url(${background})` }}>
      <div className="flex min-h-screen flex-col items-center justify-center bg-white/60 px-4 py-16">
        <select
          aria-label={t.changeLanguage}
          className="absolute right-4 top-4 rounded border border-[#0b2a55]/30 bg-white/95 px-2 py-1 text-sm text-[#0b2a55]"
          value={language}
          onChange={(e) => choose(e.target.value as typeof language)}
        >
          {LANGUAGES.map((l) => (
            <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>
          ))}
        </select>

        <section className="w-full max-w-[700px] rounded-3xl bg-white/[0.96] px-6 py-10 text-center shadow-2xl sm:px-10 sm:py-12" data-testid="welcome-card">
          <h1 className="text-3xl font-extrabold text-[#174b75] sm:text-[2.6rem] sm:leading-tight">{t.welcomeTitle}</h1>
          <p className="mt-4 text-lg font-bold text-[#c8620d] sm:text-xl">{t.welcomeSubtitle}</p>
          <p className="mx-auto mt-6 max-w-xl text-base leading-relaxed text-[#3c4656] sm:text-lg">{t.welcomeText}</p>

          <div className="mt-8 space-y-4">
            {signedIn ? (
              <Link to="/citizen" className={`${BUTTON} bg-[#1b6b3a] hover:bg-[#155a30]`} data-testid="continue-signed-in">{t.authContinue}</Link>
            ) : (
              <>
                <Link to="/register" className={`${BUTTON} bg-[#1b6b3a] hover:bg-[#155a30]`} data-testid="go-register">{t.welcomeRegister}</Link>
                <Link to="/login" className={`${BUTTON} bg-[#174b75] hover:bg-[#0b2a55]`} data-testid="go-login">{t.welcomeSignIn}</Link>
              </>
            )}
          </div>

          <p className="mt-8 text-sm text-[#5b6472]">
            {t.welcomeValues} •{" "}
            <Link to="/officer" className="font-bold text-[#174b75] hover:underline">{t.welcomeOfficer}</Link>
          </p>
        </section>
      </div>
    </main>
  );
}
