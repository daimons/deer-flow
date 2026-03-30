"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";

interface KnowledgeBase {
  id: string;
  name: string;
  description: string;
  owner_id: string | null;
  is_public: boolean;
  doc_count: number;
  ready_count: number;
  created_at: string;
  updated_at: string;
}

function CreateBaseDialog({
  isAdmin,
  onClose,
  onCreate,
}: {
  isAdmin: boolean;
  onClose: () => void;
  onCreate: (name: string, description: string, isPublic: boolean) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [isPublic, setIsPublic] = useState(false);
  const [saving, setSaving] = useState(false);

  const handleCreate = async () => {
    if (!name.trim()) return;
    setSaving(true);
    await onCreate(name, description, isPublic);
    setSaving(false);
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
      <div className="w-full max-w-md rounded-xl bg-gray-900 p-6 shadow-xl">
        <h2 className="mb-4 text-lg font-bold text-white">Create Knowledge Base</h2>
        <div className="space-y-4">
          <div>
            <label className="mb-1 block text-sm text-gray-400">Name</label>
            <input type="text" value={name} onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Product Documentation"
              className="w-full rounded-lg bg-gray-800 px-3 py-2 text-white outline-none focus:ring-2 focus:ring-blue-500" />
          </div>
          <div>
            <label className="mb-1 block text-sm text-gray-400">Description</label>
            <input type="text" value={description} onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional description"
              className="w-full rounded-lg bg-gray-800 px-3 py-2 text-white outline-none focus:ring-2 focus:ring-blue-500" />
          </div>
          {isAdmin && (
            <label className="flex cursor-pointer items-center gap-3 rounded-lg border border-gray-700 bg-gray-800 p-3">
              <input type="checkbox" checked={isPublic} onChange={(e) => setIsPublic(e.target.checked)} className="accent-blue-500" />
              <div>
                <span className="font-medium text-white">Public Knowledge Base</span>
                <p className="text-xs text-gray-500">Visible to all users during search</p>
              </div>
            </label>
          )}
        </div>
        <div className="mt-6 flex justify-end gap-3">
          <button onClick={onClose} className="rounded-lg bg-gray-800 px-4 py-2 text-sm text-gray-300 hover:bg-gray-700">Cancel</button>
          <button onClick={handleCreate} disabled={saving || !name.trim()}
            className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50">
            {saving ? "Creating..." : "Create"}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function KnowledgePage() {
  const router = useRouter();
  const [bases, setBases] = useState<KnowledgeBase[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [userRole, setUserRole] = useState<string>("user");

  const fetchBases = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const resp = await fetch("/api/knowledge/bases", { credentials: "include" });
      if (resp.status === 401) { router.push("/login"); return; }
      if (resp.status === 403) { setError("Access denied"); return; }
      if (!resp.ok) { setError(`Error: ${resp.status}`); return; }
      const json = await resp.json();
      setBases(json.bases || []);
    } catch { setError("Failed to fetch knowledge bases"); }
    finally { setLoading(false); }
  }, [router]);

  useEffect(() => {
    fetchBases();
    fetch("/api/users/me", { credentials: "include" })
      .then((r) => r.ok ? r.json() : null)
      .then((data) => { if (data?.role) setUserRole(data.role); })
      .catch(() => {});
  }, [fetchBases]);

  const handleCreate = async (name: string, description: string, isPublic: boolean) => {
    const resp = await fetch("/api/knowledge/bases", {
      method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, description, is_public: isPublic }),
    });
    if (!resp.ok) { const err = await resp.json(); alert(err.detail || "Failed to create"); return; }
    await fetchBases();
  };

  const handleDelete = async (base: KnowledgeBase) => {
    if (!confirm(`Delete "${base.name}"? All documents will be permanently removed.`)) return;
    await fetch(`/api/knowledge/bases/${base.id}`, { method: "DELETE", credentials: "include" });
    await fetchBases();
  };

  const publicBases = bases.filter((b) => b.is_public);
  const personalBases = bases.filter((b) => !b.is_public);

  return (
    <div className="min-h-screen bg-gray-950 p-8 text-white">
      <div className="mx-auto max-w-5xl">
        <div className="mb-8 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">Knowledge Base</h1>
            <p className="mt-1 text-sm text-gray-400">Manage document knowledge bases</p>
          </div>
          <div className="flex gap-3">
            <button onClick={() => setShowCreate(true)}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700">+ New</button>
            <button onClick={() => router.push("/")}
              className="rounded-lg bg-gray-800 px-4 py-2 text-sm text-gray-300 hover:bg-gray-700">Back</button>
          </div>
        </div>

        {error && <div className="mb-6 rounded-lg bg-red-900/50 p-4 text-red-300">{error}</div>}
        {loading && <div className="py-12 text-center text-gray-500">Loading...</div>}

        {!loading && (
          <>
            {publicBases.length > 0 && (
              <div className="mb-8">
                <h2 className="mb-4 text-lg font-semibold text-gray-300">Public Knowledge Bases</h2>
                <div className="space-y-3">
                  {publicBases.map((b) => (
                    <div key={b.id} className="flex items-center justify-between rounded-xl bg-gray-900 p-4">
                      <div className="flex-1 cursor-pointer" onClick={() => router.push(`/admin/knowledge/${b.id}`)}>
                        <div className="flex items-center gap-2">
                          <span className="font-medium">{b.name}</span>
                          <span className="rounded-full bg-green-500/20 px-2 py-0.5 text-xs text-green-400">Public</span>
                        </div>
                        <p className="mt-1 text-sm text-gray-500">{b.description || "No description"} · {b.ready_count}/{b.doc_count} documents ready</p>
                      </div>
                      {userRole === "admin" && (
                        <button onClick={() => handleDelete(b)} className="rounded bg-red-900/50 px-3 py-1 text-xs text-red-400 hover:bg-red-900">Delete</button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div>
              <h2 className="mb-4 text-lg font-semibold text-gray-300">My Knowledge Bases</h2>
              {personalBases.length === 0 ? (
                <div className="py-8 text-center text-gray-500">No personal knowledge bases yet</div>
              ) : (
                <div className="space-y-3">
                  {personalBases.map((b) => (
                    <div key={b.id} className="flex items-center justify-between rounded-xl bg-gray-900 p-4">
                      <div className="flex-1 cursor-pointer" onClick={() => router.push(`/admin/knowledge/${b.id}`)}>
                        <div className="font-medium">{b.name}</div>
                        <p className="mt-1 text-sm text-gray-500">{b.description || "No description"} · {b.ready_count}/{b.doc_count} documents ready</p>
                      </div>
                      <button onClick={() => handleDelete(b)} className="rounded bg-red-900/50 px-3 py-1 text-xs text-red-400 hover:bg-red-900">Delete</button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}

        {showCreate && (
          <CreateBaseDialog isAdmin={userRole === "admin"} onClose={() => setShowCreate(false)} onCreate={handleCreate} />
        )}
      </div>
    </div>
  );
}
