import type { ReactNode } from "react";
import { resolveTenantTheme } from "./themes";

export function TenantScope({
  theme,
  className,
  children,
}: {
  theme: unknown;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div data-theme={resolveTenantTheme(theme)} className={className}>
      {children}
    </div>
  );
}
