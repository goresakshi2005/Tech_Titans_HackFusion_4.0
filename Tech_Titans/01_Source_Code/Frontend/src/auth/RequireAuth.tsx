import { useEffect, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { guestFromLink } from "../citizen/CitizenApp";
import { storage } from "../citizen/storage";
import { strings } from "../shared/i18n";
import { authApi, authStorage } from "./authApi";

/**
 * Protects citizen routes behind a verified session token.
 * Kiosk receipt QR links (`?track=NVR-...&key=...`) remain accessible without signing in.
 */
export default function RequireAuth({ children }: { children: ReactNode }) {
  const location = useLocation();
  const isGuestReceipt = guestFromLink(location.search, false) !== null;
  const token = authStorage.token();
  const [status, setStatus] = useState<"checking" | "ok" | "unauth">(
    isGuestReceipt ? "ok" : token ? "checking" : "unauth",
  );

  useEffect(() => {
    if (isGuestReceipt) {
      setStatus("ok");
      return;
    }
    if (!token) {
      setStatus("unauth");
      return;
    }
    let cancelled = false;
    authApi
      .me(token)
      .then((res) => {
        if (cancelled) return;
        authStorage.saveUser(res.citizen_id, res.user);
        setStatus("ok");
      })
      .catch(() => {
        if (cancelled) return;
        authStorage.clear();
        setStatus("unauth");
      });
    return () => {
      cancelled = true;
    };
  }, [token, isGuestReceipt]);

  if (status === "checking") {
    return <div className="grid min-h-screen place-items-center bg-canvas text-muted">{strings[storage.language() ?? "en"].authChecking}</div>;
  }

  if (status === "unauth") {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }

  return children;
}
