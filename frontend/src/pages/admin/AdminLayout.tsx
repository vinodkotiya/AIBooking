import { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useMsal } from "@azure/msal-react";
import { Menu } from "lucide-react";
import { apiRequest } from "../../api/client";
import { useMe } from "../../auth/AdminBootstrap";
import { AppHeader } from "@/components/AppHeader";
import { HeaderTitle } from "@/components/HeaderTitle";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { pluralize } from "@/lib/providerLabel";
import { useProviderLabel } from "@/lib/useProviderLabel";

interface TenantInfo {
  name?: string;
  logo_url?: string | null;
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

  const email = me?.email;
  return (
    <div className="min-h-screen w-full bg-muted/40 text-foreground">
      <AppHeader
        className="sticky top-0 z-10"
        title={
          <div className="flex min-w-0 flex-col">
            <HeaderTitle name={tenant?.name || "Admin Dashboard"} logoUrl={tenant?.logo_url} />
            {tenant?.name && <span className="truncate text-xs text-muted-foreground">Admin Dashboard</span>}
          </div>
        }
        right={
          <>
            {email && (
              <span
                data-testid="admin-email"
                className="hidden max-w-[12rem] truncate text-sm text-muted-foreground md:inline"
              >
                {email}
              </span>
            )}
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
                {email && <DropdownMenuLabel className="md:hidden">{email}</DropdownMenuLabel>}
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
      <div className="mx-auto w-full max-w-md overflow-x-hidden p-4 sm:max-w-3xl md:max-w-5xl">
        <nav aria-label="Admin" className="hidden gap-1 pb-3 sm:flex">
          {navLinks.map((l) => (
            <NavLink key={l.to} to={l.to} className={linkClass}>
              {l.label}
            </NavLink>
          ))}
        </nav>
        <p className="mb-3 truncate text-sm text-muted-foreground" data-testid="tenant-timezone">
          {tenant ? `${tenant.name ? tenant.name + " · " : ""}${tenant.timezone}` : ""}
        </p>
        <main className="min-w-0">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
