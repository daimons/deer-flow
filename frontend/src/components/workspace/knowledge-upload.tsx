"use client";

import { useRef, useState } from "react";

interface KnowledgeUploadProps {
  onUploadComplete?: () => void;
}

export function KnowledgeUploadButton({ onUploadComplete }: KnowledgeUploadProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);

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
      const resp = await fetch("/api/knowledge/quick-upload", {
        method: "POST", credentials: "include", body: formData,
      });
      if (!resp.ok) {
        const err = await resp.json();
        console.error("Knowledge upload failed:", err.detail);
      }
      onUploadComplete?.();
    } catch (err) {
      console.error("Knowledge upload error:", err);
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  return (
    <>
      <input ref={fileInputRef} type="file" multiple onChange={handleUpload} className="hidden"
        accept=".pdf,.docx,.xlsx,.pptx,.md,.txt,.csv,.html,.py,.js,.ts,.json,.yaml,.png,.jpg,.jpeg" />
      <button onClick={() => fileInputRef.current?.click()} disabled={uploading}
        className="flex h-8 w-8 items-center justify-center rounded-lg text-gray-400 hover:bg-gray-800 hover:text-white disabled:opacity-50"
        title="Upload to Knowledge Base">
        {uploading ? (
          <span className="animate-spin text-xs">...</span>
        ) : (
          <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M21.44 11.05l-9.19 9.19a6 6 0 01-8.49-8.49l9.19-9.19a4 4 0 015.66 5.66l-9.2 9.19a2 2 0 01-2.83-2.83l8.49-8.48" />
          </svg>
        )}
      </button>
    </>
  );
}
