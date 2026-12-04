"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "./api";

/** GETs `path` (null: nothing yet) and keeps loading / error / data, with reload. */
export function useData<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(!!path);
  // Only the latest request's answer is kept: a slower earlier one (an older filter) can't overwrite it.
  const latest = useRef(0);
  const load = useCallback(async () => {
    if (!path) return;
    const n = ++latest.current;
    setLoading(true);
    try {
      const v = await api.get<T>(path);
      if (n !== latest.current) return;
      setData(v);
      setError(null);
    } catch (e) {
      if (n === latest.current) setError(e);
    } finally {
      if (n === latest.current) setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    void load();
  }, [load]);
  return { data, error, loading, reload: load, setData };
}
