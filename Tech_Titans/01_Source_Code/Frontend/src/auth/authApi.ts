import { storage } from "../citizen/storage";
import { ApiError } from "../shared/api";
import type { Language } from "../shared/i18n";

export type Profession = "student" | "farmer" | "teacher";
export type Gender = "male" | "female" | "other" | "prefer_not_to_say";

export type AuthUser = {
  account_id: string;
  full_name: string;
  profession: Profession | null;
  gender: Gender | null;
  email: string;
  phone: string | null;
  is_verified: boolean;
  verified_at: string | null;
  preferred_language: Language;
};

export type RegisterPayload = {
  full_name: string;
  profession: Profession;
  gender: Gender;
  email: string;
  phone?: string;
  password: string;
  preferred_language: Language;
  consent: boolean;
};

/** With the email code step off, the server signs the new account in at once and the session fields are present. */
export type RegisterResponse = {
  account_id: string;
  email: string;
  verified: boolean;
  delivery: "real" | "simulated" | "none";
  expires_in_seconds?: number;
  demo_code?: string;
} & Partial<SessionResponse>;

export type ResendResponse = {
  sent: boolean;
  delivery: "real" | "simulated";
  expires_in_seconds: number;
  demo_code?: string;
};

export type SessionResponse = {
  token: string;
  expires_at: string;
  citizen_id: string;
  user: AuthUser;
};

export type MeResponse = {
  citizen_id: string;
  expires_at: string;
  user: AuthUser;
};

const TOKEN_KEY = "nivaran.auth_token";
const USER_KEY = "nivaran.auth_user";

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    /* works for this visit only */
  }
}

export const authStorage = {
  token: () => read(TOKEN_KEY),
  user(): AuthUser | null {
    const raw = read(USER_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw) as AuthUser;
    } catch {
      return null;
    }
  },
  saveSession(session: SessionResponse) {
    write(TOKEN_KEY, session.token);
    write(USER_KEY, JSON.stringify(session.user));
    storage.setCitizenId(session.citizen_id);
    storage.setLanguage(session.user.preferred_language);
  },
  saveUser(citizenId: string, user: AuthUser) {
    write(USER_KEY, JSON.stringify(user));
    storage.setCitizenId(citizenId);
    storage.setLanguage(user.preferred_language);
  },
  clear() {
    write(TOKEN_KEY, null);
    write(USER_KEY, null);
  },
};

export function isValidEmail(value: string): boolean {
  const trimmed = value.trim();
  return trimmed.length <= 200 && /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(trimmed);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = body?.error?.message ?? message;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, message);
  }
  return res.json() as Promise<T>;
}

export const authApi = {
  /** Whether new accounts confirm their email with a six-digit code (off until a mail server is set up). */
  config: () => request<{ email_verification: boolean }>("/api/auth/config"),
  register: (payload: RegisterPayload) =>
    request<RegisterResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  verify: (email: string, code: string) =>
    request<SessionResponse>("/api/auth/verify", {
      method: "POST",
      body: JSON.stringify({ email, code }),
    }),
  resendCode: (email: string) =>
    request<ResendResponse>("/api/auth/resend-code", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  login: (email: string, password: string) =>
    request<SessionResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: (token: string) =>
    request<MeResponse>("/api/auth/me", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  logout: (token: string) =>
    request<{ ok: boolean }>("/api/auth/logout", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
};
