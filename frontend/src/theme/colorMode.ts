export type ColorMode = "light" | "dark" | "system";
export type EffectiveMode = "light" | "dark";

export const COLOR_MODE_KEY = "color-mode";
const MODES: readonly string[] = ["light", "dark", "system"];

export function resolveEffectiveMode(
  mode: ColorMode,
  prefersDark: boolean,
): EffectiveMode {
  if (mode === "light" || mode === "dark") return mode;
  return prefersDark ? "dark" : "light";
}

export function applyEffectiveMode(root: HTMLElement, eff: EffectiveMode): void {
  root.classList.toggle("dark", eff === "dark");
}

export function loadColorMode(storage: Pick<Storage, "getItem">): ColorMode {
  try {
    const v = storage.getItem(COLOR_MODE_KEY);
    return v !== null && MODES.includes(v) ? (v as ColorMode) : "system";
  } catch {
    return "system";
  }
}

export function saveColorMode(
  storage: Pick<Storage, "setItem">,
  mode: ColorMode,
): void {
  try {
    storage.setItem(COLOR_MODE_KEY, mode);
  } catch {
    // storage unavailable; ignore
  }
}
