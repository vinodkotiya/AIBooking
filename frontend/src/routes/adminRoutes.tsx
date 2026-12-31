import { Navigate } from "react-router-dom";
import type { RouteObject } from "react-router-dom";
import AdminLayout from "../pages/admin/AdminLayout";
import Bookings from "../pages/admin/Bookings";
import ProfilePage from "../pages/admin/ProfilePage";
import ProviderDetail from "../pages/admin/ProviderDetail";
import Providers from "../pages/admin/Providers";

/** Admin routes (mounted under /admin, guarded by RequireAdmin in App.tsx). */
export const adminRoutes: RouteObject[] = [
  {
    element: <AdminLayout />,
    children: [
      { index: true, element: <Navigate to="providers" replace /> },
      { path: "providers", element: <Providers /> },
      { path: "providers/:providerId", element: <ProviderDetail /> },
      { path: "bookings", element: <Bookings /> },
      { path: "profile", element: <ProfilePage /> },
    ],
  },
];
