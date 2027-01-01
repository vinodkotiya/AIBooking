import { Outlet, useLocation, useRoutes } from "react-router-dom";
import { classifyLocation } from "./lib/routing";
import { AdminBootstrap } from "./auth/AdminBootstrap";
import { RequireAdmin } from "./auth/RequireAdmin";
import { adminRoutes } from "./routes/adminRoutes";
import { publicRoutes } from "./routes/publicRoutes";

export default function App() {
  const location = useLocation();
  const element = useRoutes([
    {
      path: "/admin",
      element: (
        <RequireAdmin>
          <AdminBootstrap>
            <Outlet />
          </AdminBootstrap>
        </RequireAdmin>
      ),
      children: adminRoutes,
    },
    ...publicRoutes,
  ]);
  const kind = classifyLocation(location);
  // Landing, booking and manage pages manage their own inner width.
  if (kind === "landing" || kind === "booking" || kind === "manage") return element;
  const width = kind === "admin" ? "max-w-screen-sm md:max-w-5xl" : "max-w-screen-sm";
  return <div className={`mx-auto w-full overflow-x-hidden ${width}`}>{element}</div>;
}
