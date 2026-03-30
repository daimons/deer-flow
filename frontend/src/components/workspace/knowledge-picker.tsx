"use client";

import { useEffect, useState } from "react";

interface KnowledgeBase {
  id: string;
  name: string;
  is_public: boolean;
}

interface KnowledgePickerProps {
  visible: boolean;
  onSelect: (base: KnowledgeBase) => void;
  onClose: () => void;
}

export function KnowledgePicker({ visible, onSelect, onClose }: KnowledgePickerProps) {
  const [bases, setBases] = useState<KnowledgeBase[]>([]);

  useEffect(() => {
    if (!visible) return;
    fetch("/api/knowledge/bases", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : { bases: [] }))
      .then((data) => setBases(data.bases || []))
      .catch(() => setBases([]));
  }, [visible]);

  if (!visible) return null;

  return (
    <div className="absolute bottom-full left-0 z-50 mb-2 w-64 rounded-xl border border-gray-700 bg-gray-900 p-2 shadow-xl">
      <div className="mb-2 px-2 text-xs font-medium text-gray-500">Select Knowledge Base</div>
      {bases.length === 0 && (
        <div className="px-2 py-3 text-center text-xs text-gray-500">No knowledge bases available</div>
      )}
      {bases.map((base) => (
        <button key={base.id} onClick={() => { onSelect(base); onClose(); }}
          className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm text-gray-300 hover:bg-gray-800">
          <span>{base.name}</span>
          {base.is_public && (
            <span className="rounded-full bg-green-500/20 px-1.5 py-0.5 text-[10px] text-green-400">Public</span>
          )}
        </button>
      ))}
    </div>
  );
}
