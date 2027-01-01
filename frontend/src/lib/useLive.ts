import { useCallback, useEffect, useState } from "react";
import { api, messageOf } from "./api";

/** Loads a path and keeps it fresh. Old data stays visible while new data loads or fails. */
export function useLive<T>(path: string, seconds = 10) {
  const [state, setState] = useState<{ path: string; data: T | null; error: string | null }>({
    path,
    data: null,
    error: null,
  });
  const [round, setRound] = useState(0);

  useEffect(() => {
    let current = true;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      if (!document.hidden) {
        try {
          const data = await api<T>(path);
          if (current) setState({ path, data, error: null });
        } catch (e) {
          // Keep the old data only if it belongs to this path.
          if (current)
            setState((s) => ({ path, data: s.path === path ? s.data : null, error: messageOf(e) }));
        }
      }
      if (current) timer = setTimeout(load, seconds * 1000);
    };
    const wake = () => {
      if (document.hidden) return;
      clearTimeout(timer);
      load();
    };
    load();
    document.addEventListener("visibilitychange", wake);
    return () => {
      current = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", wake);
    };
  }, [path, seconds, round]);

  const fresh = state.path === path;
  return {
    data: fresh ? state.data : null,
    error: fresh ? state.error : null,
    reload: useCallback(() => setRound((n) => n + 1), []),
  };
}
