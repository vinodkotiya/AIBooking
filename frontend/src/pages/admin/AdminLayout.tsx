import { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useMsal } from "@azure/msal-react";
import { Menu } from "lucide-react";
import { apiRequest } from "../../api/client";
import { useMe } from "../../auth/AdminBootstrap";
import { AppHeader } from "@/components/AppHeader";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { pluralize } from "@/lib/providerLabel";
import { useProviderLabel } from "@/lib/useProviderLabel";

interface TenantInfo {
  name?: string;
  timezone: string;
}

export const ADMIN_NAV_LINKS: { to: string; label: string }[] = [
  { to: "/admin/providers", label: "Providers" },
  { to: "/admin/bookings", label: "Bookings" },
  { to: "/admin/profile", label: "Profile" },
];

const linkClass = ({ isActive }: { isActive: boolean }) =>
  cn(
    "inline-flex min-h-11 min-w-11 items-center justify-center rounded-md px-3 text-sm font-medium transition-colors",
    isActive
      ? "bg-primary text-primary-foreground"
      : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
  );

export default function AdminLayout() {
  const { instance } = useMsal();
  const me = useMe();
  const hookLabel = useProviderLabel();
  const [fetched, setFetched] = useState<TenantInfo | null>(null);
  const tenant: TenantInfo | null = me?.tenant ?? fetched;
  const setTenant = setFetched;
  const providerLabel = me?.tenant?.provider_label?.trim() || hookLabel;
  const navLinks = ADMIN_NAV_LINKS.map((l) =>
    l.to === "/admin/providers" ? { ...l, label: pluralize(providerLabel) } : l,
  );

  useEffect(() => {
    if (me?.tenant) return;
    const controller = new AbortController();
    apiRequest<TenantInfo>("/admin/tenant", { signal: controller.signal })
      .then(setTenant)
      .catch(() => {
        /* timezone display is optional; errors (401) are handled by the client */
      });
    return () => controller.abort();
  }, [me]);

  return (
    <div className="flex min-h-screen w-full flex-col bg-background text-foreground">
      <AppHeader
        title={
          <p className="truncate text-sm text-muted-foreground" data-testid="tenant-timezone">
            {tenant ? `${tenant.name ? tenant.name + " · " : ""}${tenant.timezone}` : ""}
          </p>
        }
        right={
          <>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  type="button"
                  variant="outline"
                  size="icon"
                  aria-label="Admin menu"
                  className="min-h-11 min-w-11 sm:hidden"
                >
                  <Menu className="size-5" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                {navLinks.map((l) => (
                  <DropdownMenuItem key={l.to} asChild className="min-h-11">
                    <NavLink to={l.to}>{l.label}</NavLink>
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
            <Button
              type="button"
              variant="outline"
              className="min-h-11 min-w-11"
              onClick={() => void instance.logoutRedirect({ postLogoutRedirectUri: window.location.origin })}
            >
              Sign out
            </Button>
          </>
        }
      />
      <nav aria-label="Admin" className="hidden gap-1 border-b p-2 sm:flex">
        {navLinks.map((l) => (
          <NavLink key={l.to} to={l.to} className={linkClass}>
            {l.label}
          </NavLink>
        ))}
      </nav>
      <main className="w-full min-w-0 flex-1 overflow-x-hidden p-2 md:p-4">
        <Outlet />
      </main>
    </div>
  );
}
