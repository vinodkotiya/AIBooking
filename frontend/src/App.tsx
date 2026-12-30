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
  if (classifyLocation(location) === "landing") return element;
  return <div className="mx-auto w-full max-w-screen-sm overflow-x-hidden">{element}</div>;
}
