import { createContext } from "react";
import type { ColorMode, EffectiveMode } from "./colorMode";

export interface ColorModeValue {
  mode: ColorMode;
  effective: EffectiveMode;
  setMode: (m: ColorMode) => void;
}

export const ColorModeContext = createContext<ColorModeValue | null>(null);
