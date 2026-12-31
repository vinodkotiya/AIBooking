import { useEffect, useState } from "react";
import { getTenant } from "@/api/adminTenant";
import { DEFAULT_PROVIDER_LABEL } from "@/lib/providerLabel";

let cached: string | null = null;
let inflight: Promise<string> | null = null;

function load(): Promise<string> {
  if (cached !== null) return Promise.resolve(cached);
  if (!inflight) {
    inflight = getTenant()
      .then((t) => {
        cached = t.provider_label?.trim() || DEFAULT_PROVIDER_LABEL;
        return cached;
      })
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}

/** Call after the label is saved so the next load refetches. */
export function resetProviderLabelCache(): void {
  cached = null;
}

/** Singular provider label of the admin's tenant; "Provider" until loaded or on error. */
export function useProviderLabel(): string {
  const [label, setLabel] = useState<string>(cached ?? DEFAULT_PROVIDER_LABEL);
  useEffect(() => {
    let alive = true;
    load()
      .then((l) => alive && setLabel(l))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);
  return label;
}
