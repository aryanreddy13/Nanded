import { useCallback, useEffect, useRef, useState } from "react";

/** Loads a list once and again on demand. `data` stays null until the first answer. */
export function useLoad<T>(fetcher: () => Promise<T>, version = 0) {
  const [data, setData] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  const latest = useRef(fetcher);
  latest.current = fetcher;
  const reload = useCallback(() => {
    setFailed(false);
    return latest.current().then(setData).catch(() => setFailed(true));
  }, []);
  useEffect(() => { void reload(); }, [reload, version]);
  return { data, failed, reload };
}
