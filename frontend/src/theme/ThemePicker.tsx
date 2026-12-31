import { cn } from "@/lib/utils";
import { TENANT_THEMES, type TenantTheme } from "./themes";

const LABELS: Record<TenantTheme, string> = {
  neutral: "Neutral",
  wellness: "Wellness",
  warm: "Warm",
};

// Swatch colors are fixed so each option previews its own theme.
const SWATCHES: Record<TenantTheme, string> = {
  neutral: "oklch(0.205 0 0)",
  wellness: "oklch(0.6 0.12 175)",
  warm: "oklch(0.65 0.16 45)",
};

export function ThemePicker({
  value,
  onChange,
}: {
  value: TenantTheme;
  onChange: (t: TenantTheme) => void;
}) {
  return (
    <div role="radiogroup" aria-label="Theme" className="flex flex-wrap gap-2">
      {TENANT_THEMES.map((t) => {
        const checked = t === value;
        return (
          <button
            key={t}
            type="button"
            role="radio"
            aria-checked={checked}
            tabIndex={checked ? 0 : -1}
            onClick={() => onChange(t)}
            onKeyDown={(e) => {
              const i = TENANT_THEMES.indexOf(t);
              let next: number;
              if (e.key === "ArrowRight" || e.key === "ArrowDown") next = i + 1;
              else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = i - 1;
              else return;
              e.preventDefault();
              const n = (next + TENANT_THEMES.length) % TENANT_THEMES.length;
              onChange(TENANT_THEMES[n]);
              const siblings = e.currentTarget.parentElement?.querySelectorAll<HTMLElement>(
                '[role="radio"]',
              );
              siblings?.[n]?.focus();
            }}
            className={cn(
              "flex min-h-11 items-center gap-2 rounded-md border px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              checked ? "border-primary ring-2 ring-primary" : "border-input",
            )}
          >
            <span
              aria-hidden="true"
              className="size-5 rounded-full border"
              style={{ backgroundColor: SWATCHES[t] }}
            />
            {LABELS[t]}
          </button>
        );
      })}
    </div>
  );
}
