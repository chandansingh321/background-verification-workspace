interface StatusBadgeProps {
  status: string;
}

const STYLE_MAP: Record<string, string> = {
  VERIFIED: "bg-emerald-100 text-emerald-800 border-emerald-200",
  APPROVED: "bg-emerald-100 text-emerald-800 border-emerald-200",
  EXTRACTION_COMPLETED: "bg-sky-100 text-sky-800 border-sky-200",
  DOCUMENT_UPLOADED: "bg-slate-100 text-slate-700 border-slate-200",
  PROCESSING: "bg-indigo-100 text-indigo-800 border-indigo-200",
  PENDING_VERIFICATION: "bg-amber-100 text-amber-800 border-amber-200",
  MANUAL_REVIEW_REQUIRED: "bg-orange-100 text-orange-800 border-orange-200",
  UNABLE_TO_VERIFY: "bg-zinc-100 text-zinc-800 border-zinc-300",
  DISCREPANCY_FOUND: "bg-rose-100 text-rose-800 border-rose-200",
  REJECTED: "bg-rose-100 text-rose-800 border-rose-200",
  high: "bg-rose-100 text-rose-800 border-rose-200",
  critical: "bg-red-200 text-red-900 border-red-300",
  medium: "bg-amber-100 text-amber-800 border-amber-200",
  low: "bg-slate-100 text-slate-700 border-slate-200",
};

export function StatusBadge({ status }: StatusBadgeProps) {
  const classes =
    STYLE_MAP[status] || "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${classes}`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}
