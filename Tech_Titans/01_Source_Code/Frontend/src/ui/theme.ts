// Light or dark, remembered per browser. Storage can be blocked, so never throw.
export type Theme = "light" | "dark";

const KEY = "nivaran.theme";

export function currentTheme(): Theme {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    /* fall through to the system setting */
  }
  return typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function applyTheme(theme: Theme = currentTheme()): void {
  document.documentElement.dataset.theme = theme;
}

export function saveTheme(theme: Theme): void {
  applyTheme(theme);
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* works for this visit only */
  }
}

// Larger text for the citizen-facing pages, remembered the same way (docs/DECISIONS.md #169).
export type TextSize = "normal" | "large";

const TEXT_KEY = "nivaran.text";

export function currentTextSize(): TextSize {
  try {
    return localStorage.getItem(TEXT_KEY) === "large" ? "large" : "normal";
  } catch {
    return "normal";
  }
}

/** Every size in the app is in rem, so one attribute on the root scales text, spacing and buttons together. */
export function applyTextSize(size: TextSize = currentTextSize()): void {
  if (size === "large") document.documentElement.dataset.text = "large";
  else delete document.documentElement.dataset.text;
}

export function saveTextSize(size: TextSize): void {
  applyTextSize(size);
  try {
    localStorage.setItem(TEXT_KEY, size);
  } catch {
    /* works for this visit only */
  }
}
