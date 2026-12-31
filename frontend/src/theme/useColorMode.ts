import { useContext } from "react";
import { ColorModeContext, type ColorModeValue } from "./colorModeContext";

export function useColorMode(): ColorModeValue {
  const ctx = useContext(ColorModeContext);
  if (!ctx) throw new Error("useColorMode must be used within ColorModeProvider");
  return ctx;
}
