import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  applyEffectiveMode,
  loadColorMode,
  resolveEffectiveMode,
  saveColorMode,
  type ColorMode,
} from "./colorMode";
import { ColorModeContext } from "./colorModeContext";

const QUERY = "(prefers-color-scheme: dark)";

function systemPrefersDark(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia(QUERY).matches
    : false;
}

function safeStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function ColorModeProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<ColorMode>(() => {
    const s = safeStorage();
    return s ? loadColorMode(s) : "system";
  });
  const [prefersDark, setPrefersDark] = useState<boolean>(systemPrefersDark);

  useEffect(() => {
    if (mode !== "system" || typeof window.matchMedia !== "function") return;
    const mql = window.matchMedia(QUERY);
    setPrefersDark(mql.matches);
    const onChange = (e: MediaQueryListEvent) => setPrefersDark(e.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, [mode]);

  const effective = resolveEffectiveMode(mode, prefersDark);

  useEffect(() => {
    applyEffectiveMode(document.documentElement, effective);
  }, [effective]);

  const setMode = useCallback((m: ColorMode) => {
    setModeState(m);
    const s = safeStorage();
    if (s) saveColorMode(s, m);
  }, []);

  const value = useMemo(
    () => ({ mode, effective, setMode }),
    [mode, effective, setMode],
  );

  return (
    <ColorModeContext.Provider value={value}>{children}</ColorModeContext.Provider>
  );
}
