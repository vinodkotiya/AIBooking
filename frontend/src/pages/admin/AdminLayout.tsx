import { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useMsal } from "@azure/msal-react";
import { apiRequest } from "../../api/client";
import { useMe } from "../../auth/AdminBootstrap";

interface TenantInfo {
  name?: string;
  timezone: string;
}

export const ADMIN_NAV_LINKS: { to: string; label: string }[] = [
  { to: "/admin/services", label: "Services" },
  { to: "/admin/providers", label: "Providers" },
  { to: "/admin/availability", label: "Availability" },
  { to: "/admin/bookings", label: "Bookings" },
  { to: "/admin/profile", label: "Profile" },
];

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded px-3 text-sm font-medium ${
    isActive ? "bg-blue-600 text-white" : "text-gray-700 hover:bg-gray-100"
  }`;

export default function AdminLayout() {
  const { instance } = useMsal();
  const me = useMe();
  const [fetched, setFetched] = useState<TenantInfo | null>(null);
  const tenant: TenantInfo | null = me?.tenant ?? fetched;
  const setTenant = setFetched;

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
    <div className="flex min-h-screen w-full flex-col">
      <header className="border-b bg-white">
        <div className="flex items-center justify-between gap-2 p-2">
          <p className="text-sm text-gray-600" data-testid="tenant-timezone">
            {tenant ? `${tenant.name ? tenant.name + " · " : ""}${tenant.timezone}` : ""}
          </p>
          <button
            type="button"
            className="min-h-[44px] min-w-[44px] rounded border px-3 text-sm"
            onClick={() => void instance.logoutRedirect({ postLogoutRedirectUri: window.location.origin })}
          >
            Sign out
          </button>
        </div>
        <nav aria-label="Admin" className="flex flex-wrap gap-1 p-2">
          {ADMIN_NAV_LINKS.map((l) => (
            <NavLink key={l.to} to={l.to} className={linkClass}>
              {l.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main className="w-full min-w-0 flex-1 overflow-x-hidden p-2">
        <Outlet />
      </main>
    </div>
  );
}
