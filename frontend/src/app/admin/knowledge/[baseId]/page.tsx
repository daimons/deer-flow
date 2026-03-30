"use client";

import { useEffect, useState, useCallback, useRef } from "react";
import { useRouter, useParams } from "next/navigation";

interface Document {
  id: string;
  filename: string;
  file_type: string;
  file_size: number;
  status: "pending" | "processing" | "ready" | "failed";
  chunk_count: number;
  error_message: string | null;
  uploaded_by: string;
  created_at: string;
  updated_at: string;
}

const STATUS_STYLES: Record<string, string> = {
  ready: "text-green-400",
  processing: "text-amber-400",
  pending: "text-gray-400",
  failed: "text-red-400",
};

const STATUS_ICONS: Record<string, string> = {
  ready: "\u2705",
  processing: "\u23F3",
  pending: "\u23F3",
  failed: "\u274C",
};

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function DocumentsPage() {
  const router = useRouter();
  const params = useParams();
  const baseId = params.baseId as string;
  const [documents, setDocuments] = useState<Document[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  const fetchDocuments = useCallback(async () => {
    setError("");
    try {
      const resp = await fetch(`/api/knowledge/bases/${baseId}/documents`, { credentials: "include" });
      if (resp.status === 401) { router.push("/login"); return; }
      if (!resp.ok) { setError(`Error: ${resp.status}`); return; }
      const json = await resp.json();
      setDocuments(json.documents || []);
    } catch { setError("Failed to fetch documents"); }
    finally { setLoading(false); }
  }, [baseId, router]);

  useEffect(() => { fetchDocuments(); }, [fetchDocuments]);

  useEffect(() => {
    const hasProcessing = documents.some((d) => d.status === "pending" || d.status === "processing");
    if (!hasProcessing) return;
    const interval = setInterval(fetchDocuments, 3000);
    return () => clearInterval(interval);
  }, [documents, fetchDocuments]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    setUploading(true);
    const formData = new FormData();
    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      if (file) formData.append("files", file);
    }
    try {
      const resp = await fetch(`/api/knowledge/bases/${baseId}/documents`, {
        method: "POST", credentials: "include", body: formData,
      });
      if (!resp.ok) { const err = await resp.json(); alert(err.detail || "Upload failed"); }
      await fetchDocuments();
    } catch { alert("Upload failed"); }
    finally { setUploading(false); if (fileInputRef.current) fileInputRef.current.value = ""; }
  };

  const handleDelete = async (doc: Document) => {
    if (!confirm(`Delete "${doc.filename}"?`)) return;
    await fetch(`/api/knowledge/documents/${doc.id}`, { method: "DELETE", credentials: "include" });
    await fetchDocuments();
  };

  return (
    <div className="min-h-screen bg-gray-950 p-8 text-white">
      <div className="mx-auto max-w-5xl">
        <div className="mb-8 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <button onClick={() => router.push("/admin/knowledge")} className="text-gray-400 hover:text-white">&larr;</button>
            <h1 className="text-2xl font-bold">Documents</h1>
          </div>
          <div className="flex gap-3">
            <input ref={fileInputRef} type="file" multiple onChange={handleUpload} className="hidden"
              accept=".pdf,.docx,.xlsx,.pptx,.md,.txt,.csv,.html,.py,.js,.ts,.json,.yaml,.png,.jpg,.jpeg" />
            <button onClick={() => fileInputRef.current?.click()} disabled={uploading}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50">
              {uploading ? "Uploading..." : "Upload Documents"}
            </button>
          </div>
        </div>

        {error && <div className="mb-6 rounded-lg bg-red-900/50 p-4 text-red-300">{error}</div>}
        {loading && <div className="py-12 text-center text-gray-500">Loading...</div>}

        {!loading && documents.length === 0 && !error && (
          <div className="py-12 text-center text-gray-500">No documents yet. Upload some files to get started.</div>
        )}

        {!loading && documents.length > 0 && (
          <div className="rounded-xl bg-gray-900">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-800 text-left text-gray-400">
                  <th className="p-4">Filename</th>
                  <th className="p-4">Type</th>
                  <th className="p-4">Size</th>
                  <th className="p-4">Chunks</th>
                  <th className="p-4">Status</th>
                  <th className="p-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {documents.map((doc) => (
                  <tr key={doc.id} className="border-b border-gray-800/50">
                    <td className="p-4"><div className="font-medium">{doc.filename}</div></td>
                    <td className="p-4 font-mono text-xs text-gray-400">{doc.file_type}</td>
                    <td className="p-4 text-gray-400">{formatSize(doc.file_size)}</td>
                    <td className="p-4 font-mono text-gray-400">{doc.status === "ready" ? doc.chunk_count : "--"}</td>
                    <td className="p-4">
                      <span className={STATUS_STYLES[doc.status] || "text-gray-400"}>
                        {STATUS_ICONS[doc.status]} {doc.status}
                      </span>
                      {doc.error_message && (
                        <div className="mt-1 text-xs text-red-400" title={doc.error_message}>{doc.error_message.slice(0, 60)}</div>
                      )}
                    </td>
                    <td className="p-4 text-right">
                      <button onClick={() => handleDelete(doc)} className="rounded bg-red-900/50 px-3 py-1 text-xs text-red-400 hover:bg-red-900">Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
