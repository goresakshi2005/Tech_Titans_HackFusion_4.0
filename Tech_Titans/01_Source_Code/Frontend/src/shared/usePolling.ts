import { useCallback, useEffect, useRef, useState } from "react";

const POLL_MS = 3000;

/** Loads now and every 3 seconds (spec section 12). `key` restarts it; null pauses it. */
export function usePolling<T>(key: string | null, load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const latest = useRef(load);
  latest.current = load;
  const run = useRef(0);
  const waiting = useRef(0);

  const refresh = useCallback(async () => {
    const mine = ++run.current; // a slow, older answer must not replace a newer one
    waiting.current++;
    try {
      const value = await latest.current();
      if (mine !== run.current) return;
      setData(value);
      setError(null);
    } catch (e) {
      if (mine === run.current) setError(e);
    } finally {
      waiting.current--;
    }
  }, []);

  useEffect(() => {
    setData(null);
    setError(null);
    if (key === null) return;
    void refresh();
    // The timer never starts a request while one is still out: when an answer takes longer than the
    // interval, each new request would otherwise discard the one before it and nothing would ever show.
    const timer = setInterval(() => {
      if (waiting.current === 0) void refresh();
    }, POLL_MS);
    return () => {
      run.current++;
      clearInterval(timer);
    };
  }, [key, refresh]);

  return { data, error, refresh };
}
