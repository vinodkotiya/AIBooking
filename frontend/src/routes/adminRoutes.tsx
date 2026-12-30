import { Navigate } from "react-router-dom";
import type { RouteObject } from "react-router-dom";
import AdminLayout from "../pages/admin/AdminLayout";
import Availability from "../pages/admin/Availability";
import Bookings from "../pages/admin/Bookings";
import ProfilePage from "../pages/admin/ProfilePage";
import Providers from "../pages/admin/Providers";
import Services from "../pages/admin/Services";

/** Admin routes (mounted under /admin, guarded by RequireAdmin in App.tsx). */
export const adminRoutes: RouteObject[] = [
  {
    element: <AdminLayout />,
    children: [
      { index: true, element: <Navigate to="services" replace /> },
      { path: "services", element: <Services /> },
      { path: "providers", element: <Providers /> },
      { path: "availability", element: <Availability /> },
      { path: "bookings", element: <Bookings /> },
      { path: "profile", element: <ProfilePage /> },
    ],
  },
];
