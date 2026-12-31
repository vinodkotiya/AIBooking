import * as React from "react";
import { Toaster as Sonner, type ToasterProps } from "sonner";

function currentMode(): "light" | "dark" {
  if (typeof document === "undefined") return "light";
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

const Toaster = ({ theme, ...props }: ToasterProps) => {
  const [mode, setMode] = React.useState<"light" | "dark">(currentMode);

  React.useEffect(() => {
    if (theme) return;
    setMode(currentMode());
    const observer = new MutationObserver(() => setMode(currentMode()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, [theme]);

  return (
    <Sonner
      theme={theme ?? mode}
      className="toaster group"
      style={
        {
          "--normal-bg": "var(--popover)",
          "--normal-text": "var(--popover-foreground)",
          "--normal-border": "var(--border)",
        } as React.CSSProperties
      }
      {...props}
    />
  );
};

export { Toaster };
