import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  createProvider,
  deleteProvider,
  listProviders,
  updateProvider,
} from "../../api/adminProviders";
import type { Provider } from "../../api/adminProviders";
import { ConflictError, ValidationError } from "../../api/client";

export const PROVIDER_IN_USE_MESSAGE = "Provider is in use by a service";

export default function Providers() {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [imageUrl, setImageUrl] = useState("");
  const [nameError, setNameError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setProviders(await listProviders());
      setError(null);
    } catch {
      setError("Could not load providers.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function resetForm() {
    setEditingId(null);
    setName("");
    setImageUrl("");
    setNameError(null);
  }

  function startEdit(p: Provider) {
    setEditingId(p.id);
    setName(p.name);
    setImageUrl(p.image_url ?? "");
    setNameError(null);
    setError(null);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setNameError("Name is required");
      return;
    }
    setBusy(true);
    setNameError(null);
    setError(null);
    const input = { name: name.trim(), image_url: imageUrl.trim() || null };
    try {
      if (editingId) await updateProvider(editingId, input);
      else await createProvider(input);
      resetForm();
      await load();
    } catch (err) {
      if (err instanceof ValidationError) {
        setNameError(err.fieldErrors.name ?? "Invalid provider details");
      } else {
        setError("Could not save provider.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function onDelete(p: Provider) {
    setBusy(true);
    setError(null);
    try {
      await deleteProvider(p.id);
      if (editingId === p.id) resetForm();
      await load();
    } catch (err) {
      setError(err instanceof ConflictError ? PROVIDER_IN_USE_MESSAGE : "Could not delete provider.");
    } finally {
      setBusy(false);
    }
  }

  const btn =
    "min-h-[44px] min-w-[44px] rounded-md px-4 py-2 text-sm font-medium disabled:opacity-50";

  return (
    <div className="mx-auto w-full max-w-screen-sm space-y-4 overflow-x-hidden p-4">
      <h1 className="text-xl font-semibold">Providers</h1>

      {error && (
        <p role="alert" className="rounded-md bg-red-50 p-3 text-sm text-red-700">
          {error}
        </p>
      )}

      <form onSubmit={onSubmit} className="space-y-3 rounded-md border p-3" noValidate>
        <h2 className="font-medium">{editingId ? "Edit provider" : "Add provider"}</h2>
        <div>
          <label htmlFor="provider-name" className="block text-sm">
            Name
          </label>
          <input
            id="provider-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            aria-invalid={nameError ? true : undefined}
            className="min-h-[44px] w-full rounded-md border px-3"
          />
          {nameError && (
            <p role="alert" className="text-sm text-red-700">
              {nameError}
            </p>
          )}
        </div>
        <div>
          <label htmlFor="provider-image" className="block text-sm">
            Image URL (optional)
          </label>
          <input
            id="provider-image"
            value={imageUrl}
            onChange={(e) => setImageUrl(e.target.value)}
            className="min-h-[44px] w-full rounded-md border px-3"
          />
        </div>
        <div className="flex gap-2">
          <button type="submit" disabled={busy} className={`${btn} bg-blue-600 text-white`}>
            {editingId ? "Save" : "Add"}
          </button>
          {editingId && (
            <button type="button" onClick={resetForm} className={`${btn} border`}>
              Cancel
            </button>
          )}
        </div>
      </form>

      {loading ? (
        <p role="status">Loading…</p>
      ) : providers.length === 0 ? (
        <p className="text-sm text-gray-600">No providers yet.</p>
      ) : (
        <ul className="space-y-2">
          {providers.map((p) => (
            <li
              key={p.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-3"
            >
              <span className="min-w-0 break-words font-medium">{p.name}</span>
              <span className="flex gap-2">
                <button
                  type="button"
                  onClick={() => startEdit(p)}
                  aria-label={`Edit ${p.name}`}
                  className={`${btn} border`}
                >
                  Edit
                </button>
                <button
                  type="button"
                  onClick={() => void onDelete(p)}
                  disabled={busy}
                  aria-label={`Delete ${p.name}`}
                  className={`${btn} border border-red-600 text-red-700`}
                >
                  Delete
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
