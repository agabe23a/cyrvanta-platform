"use client";

import { useCallback, useEffect, useState } from "react";

/**
 * Synchronizes local component state (tabs, symbols, timeframes, filters) with URL query parameters
 * cleanly using history.replaceState without triggering page reloads or scroll jumps.
 */
export function useUrlParam<T extends string>(
  key: string,
  defaultValue: T,
  allowedValues?: readonly T[],
): [T, (next: T) => void] {
  const [value, setValue] = useState<T>(defaultValue);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const raw = new URLSearchParams(window.location.search).get(key);
    if (raw) {
      const candidate = raw as T;
      if (!allowedValues || allowedValues.includes(candidate)) {
        setValue(candidate);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const update = useCallback(
    (next: T) => {
      setValue(next);
      if (typeof window === "undefined") return;
      const url = new URL(window.location.href);
      if (!next || next === defaultValue) {
        url.searchParams.delete(key);
      } else {
        url.searchParams.set(key, next);
      }
      window.history.replaceState(null, "", url.toString());
    },
    [key, defaultValue],
  );

  return [value, update];
}
