import { useLocation, type RouteObject } from "react-router-dom";
import { classifyLocation } from "../lib/routing";
import { resolveTenantSlug } from "../lib/tenantSlug";
import LandingPage from "../pages/landing/LandingPage";
import { PublicBookingFlow } from "../pages/public/PublicBookingFlow";
import ChatPage from "../pages/public/chat/ChatPage";
import ManagePage from "../pages/public/manage/ManagePage";

function TenantFlow() {
  const location = useLocation();
  const slug = resolveTenantSlug(location);
  if (!slug) {
    const onBookPath = location.pathname.startsWith("/book/");
    return (
      <p className="p-4" role="alert">
        {onBookPath ? "Tenant not found" : "Please choose a tenant to start booking."}
      </p>
    );
  }
  return <PublicBookingFlow key={slug} slug={slug} />;
}

function RootRoute() {
  const location = useLocation();
  return classifyLocation(location) === "landing" ? <LandingPage /> : <TenantFlow />;
}

/** Public routes: `/book/:slug`, the root `?t=slug` flow, and the landing page at `/`. */
export const publicRoutes: RouteObject[] = [
  { path: "/book/:slug", element: <TenantFlow /> },
  { path: "/manage/:token", element: <ManagePage /> },
  { path: "/chat/:slug", element: <ChatPage /> },
  { path: "/", element: <RootRoute /> },
  { path: "*", element: <p className="p-4" role="alert">Page not found</p> },
];

