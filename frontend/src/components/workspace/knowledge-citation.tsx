"use client";

interface CitationProps {
  filename: string;
  heading?: string;
  page?: string | number;
  score: number;
}

export function KnowledgeCitation({ filename, heading, page, score }: CitationProps) {
  const location = [heading, page ? `p.${page}` : null].filter(Boolean).join(" · ");

  return (
    <div className="mt-2 inline-flex items-center gap-2 rounded-lg border border-gray-700 bg-gray-800/50 px-3 py-1.5 text-xs text-gray-300">
      <svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z" />
        <polyline points="14 2 14 8 20 8" />
      </svg>
      <span className="font-medium">{filename}</span>
      {location && <span className="text-gray-500">{location}</span>}
      <span className="text-gray-600">·</span>
      <span className="text-gray-500">{(score * 100).toFixed(0)}%</span>
    </div>
  );
}
