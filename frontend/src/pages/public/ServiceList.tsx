import { useEffect, useState } from "react";
import { NotFoundError } from "../../api/client";
import {
  getTenant,
  listPublicServices,
  type PublicService,
  type PublicTenant,
} from "../../api/publicApi";
import { ServiceCard } from "../../components/ServiceCard";

interface Props {
  slug: string;
  onSelectService?: (service: PublicService, tenant: PublicTenant) => void;
}

type State =
  | { kind: "loading" }
  | { kind: "not-found" }
  | { kind: "error" }
  | { kind: "ready"; tenant: PublicTenant; services: PublicService[] };

export function ServiceList({ slug, onSelectService }: Props) {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    const ctrl = new AbortController();
    setState({ kind: "loading" });
    Promise.all([getTenant(slug, ctrl.signal), listPublicServices(slug, ctrl.signal)])
      .then(([tenant, services]) => setState({ kind: "ready", tenant, services }))
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return;
        setState({ kind: e instanceof NotFoundError ? "not-found" : "error" });
      });
    return () => ctrl.abort();
  }, [slug]);

  if (state.kind === "loading") return <p role="status" className="mx-auto w-full max-w-screen-sm p-4">Loading…</p>;
  if (state.kind === "not-found") return <p role="alert" className="mx-auto w-full max-w-screen-sm p-4">Tenant not found</p>;
  if (state.kind === "error") return <p role="alert" className="mx-auto w-full max-w-screen-sm p-4">Something went wrong. Please try again.</p>;

  const { tenant, services } = state;
  return (
    <main className="mx-auto w-full max-w-screen-md overflow-x-hidden p-4">
      <h1 className="mb-4 text-2xl font-bold">{tenant.name}</h1>
      {services.length === 0 ? (
        <p>No services are available right now.</p>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {services.map((s) => (
            <ServiceCard key={s.id} service={s} onSelect={(svc) => onSelectService?.(svc, tenant)} />
          ))}
        </div>
      )}
    </main>
  );
}
