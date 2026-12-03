import { useEffect, useState } from "react";
import { Check, Download, X } from "lucide-react";
import { apiClient, extractApiError } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import type {
  AdminCandidateSummary,
  AdminDashboardStats,
  BackgroundReport,
  VerificationRequest,
} from "../types/api";

export function AdminDashboard() {
  const [stats, setStats] = useState<AdminDashboardStats | null>(null);
  const [candidates, setCandidates] = useState<AdminCandidateSummary[]>([]);
  const [verifications, setVerifications] = useState<VerificationRequest[]>([]);
  const [selectedVerification, setSelectedVerification] =
    useState<VerificationRequest | null>(null);
  const [reviewComments, setReviewComments] = useState("");
  const [resolveDiscrepancies, setResolveDiscrepancies] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submittingReview, setSubmittingReview] = useState(false);
  const [banner, setBanner] = useState<{ type: "error" | "success"; text: string } | null>(
    null
  );

  const loadAdminData = async () => {
    setLoading(true);
    try {
      const [statsRes, candRes, verRes] = await Promise.all([
        apiClient.get<AdminDashboardStats>("/admin/dashboard"),
        apiClient.get<AdminCandidateSummary[]>("/admin/candidates"),
        apiClient.get<VerificationRequest[]>("/admin/verifications"),
      ]);
      setStats(statsRes.data);
      setCandidates(candRes.data);
      setVerifications(verRes.data);
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Failed to load admin console") });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAdminData();
  }, []);

  const handleReviewSubmit = async (
    decision: "APPROVED" | "REJECTED" | "MANUAL_REVIEW_REQUIRED"
  ) => {
    if (!selectedVerification) return;
    if (reviewComments.trim().length < 3) {
      setBanner({ type: "error", text: "Please enter review comments (min 3 characters)." });
      return;
    }
    setSubmittingReview(true);
    setBanner(null);
    try {
      await apiClient.post(`/admin/verifications/${selectedVerification.id}/review`, {
        decision,
        review_comments: reviewComments.trim(),
        resolve_discrepancies: resolveDiscrepancies,
        generate_report: true,
      });
      setBanner({ type: "success", text: `Case marked ${decision} and PDF report generated.` });
      setSelectedVerification(null);
      setReviewComments("");
      setResolveDiscrepancies(false);
      await loadAdminData();
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Review submission failed") });
    } finally {
      setSubmittingReview(false);
    }
  };

  const handleDownloadLatestReport = async (candidateId: string) => {
    try {
      const listRes = await apiClient.get<BackgroundReport[]>(`/reports/${candidateId}`);
      if (listRes.data.length === 0) {
        setBanner({ type: "error", text: "No PDF report generated yet for this candidate." });
        return;
      }
      const report = listRes.data[0];
      const pdfRes = await apiClient.get<Blob>(`/reports/${report.id}/download`, {
        responseType: "blob",
      });
      const url = URL.createObjectURL(pdfRes.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${report.report_number}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Failed to download report") });
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-7xl p-6 text-sm text-slate-500">
        Loading administrator dashboard...
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">
          Administrator Review & Compliance Console
        </h1>
        <p className="text-sm text-slate-500">
          Monitor candidate verifications, inspect discrepancies, and record final human decisions.
        </p>
      </div>

      {banner && (
        <div
          role="alert"
          className={`rounded-lg border px-4 py-3 text-sm ${
            banner.type === "error"
              ? "border-rose-200 bg-rose-50 text-rose-800"
              : "border-emerald-200 bg-emerald-50 text-emerald-800"
          }`}
        >
          {banner.text}
        </div>
      )}

      {stats && (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-medium text-slate-500">Candidates</p>
            <p className="mt-1 text-2xl font-semibold text-slate-900">{stats.total_candidates}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-medium text-slate-500">Pending Review</p>
            <p className="mt-1 text-2xl font-semibold text-amber-600">
              {stats.pending_verifications}
            </p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-medium text-slate-500">Discrepancies</p>
            <p className="mt-1 text-2xl font-semibold text-rose-600">
              {stats.discrepancy_cases}
            </p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-medium text-slate-500">Approved Cases</p>
            <p className="mt-1 text-2xl font-semibold text-emerald-600">
              {stats.approved_cases}
            </p>
          </div>
        </div>
      )}

      {/* Candidate Management */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Candidates</h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="py-2 pr-4">Candidate</th>
                <th className="py-2 pr-4">Consent</th>
                <th className="py-2 pr-4">Documents</th>
                <th className="py-2 pr-4">Check Status</th>
                <th className="py-2 pr-4">Decision</th>
                <th className="py-2">Report</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {candidates.map((c) => (
                <tr key={c.candidate_id}>
                  <td className="py-3 pr-4">
                    <p className="font-medium text-slate-900">{c.full_name}</p>
                    <p className="text-xs text-slate-500">{c.email}</p>
                  </td>
                  <td className="py-3 pr-4 text-xs">
                    {c.consent_given ? "Granted" : "Missing"}
                  </td>
                  <td className="py-3 pr-4">{c.document_count}</td>
                  <td className="py-3 pr-4">
                    {c.latest_verification_status ? (
                      <StatusBadge status={c.latest_verification_status} />
                    ) : (
                      "-"
                    )}
                  </td>
                  <td className="py-3 pr-4">
                    {c.latest_admin_decision ? (
                      <StatusBadge status={c.latest_admin_decision} />
                    ) : (
                      "-"
                    )}
                  </td>
                  <td className="py-3">
                    <button
                      type="button"
                      onClick={() => handleDownloadLatestReport(c.candidate_id)}
                      className="inline-flex items-center gap-1 rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <Download className="h-3.5 w-3.5" />
                      PDF
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Verification Queue & Discrepancy Review */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Verification Cases & Review</h2>
        <div className="mt-4 space-y-3">
          {verifications.map((v) => (
            <div
              key={v.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-4"
            >
              <div>
                <p className="text-sm font-medium text-slate-900">
                  Request {v.id.slice(0, 8)} • {v.results.length} check(s) •{" "}
                  {v.discrepancies.length} discrepancy(ies)
                </p>
                <div className="mt-1 flex gap-2">
                  <StatusBadge status={v.overall_status} />
                  <StatusBadge status={v.admin_decision} />
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  setSelectedVerification(v);
                  setReviewComments(v.review_comments || "");
                }}
                className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
              >
                Review Case
              </button>
            </div>
          ))}
        </div>
      </section>

      {selectedVerification && (
        <section className="rounded-xl border border-indigo-200 bg-white p-6 shadow-md">
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-semibold text-slate-900">
              Review Verification {selectedVerification.id.slice(0, 8)}
            </h3>
            <button
              type="button"
              onClick={() => setSelectedVerification(null)}
              className="text-sm text-slate-500 hover:text-slate-700"
            >
              Close
            </button>
          </div>

          {selectedVerification.discrepancies.length > 0 && (
            <div className="mt-4 space-y-2">
              <p className="text-xs font-semibold uppercase text-rose-700">
                Discrepancies Detected
              </p>
              {selectedVerification.discrepancies.map((d) => (
                <div
                  key={d.id}
                  className="rounded-md border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold">{d.field_name}</span>
                    <StatusBadge status={d.severity} />
                  </div>
                  <p className="mt-1">{d.explanation}</p>
                  <p className="mt-1 text-rose-700">
                    Submitted: {d.submitted_value || "-"} | Extracted: {d.extracted_value || "-"} |
                    Verified: {d.verified_value || "-"}
                  </p>
                </div>
              ))}
            </div>
          )}

          <div className="mt-4 space-y-3">
            <label htmlFor="admin-comments" className="block text-xs font-medium text-slate-700">
              Review Comments
            </label>
            <textarea
              id="admin-comments"
              rows={3}
              value={reviewComments}
              onChange={(e) => setReviewComments(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              placeholder="Document manual review rationale and evidence checked..."
            />
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={resolveDiscrepancies}
                onChange={(e) => setResolveDiscrepancies(e.target.checked)}
              />
              Mark discrepancies as resolved with this review note
            </label>
            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                disabled={submittingReview}
                onClick={() => handleReviewSubmit("APPROVED")}
                className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                <Check className="h-4 w-4" />
                Approve Case
              </button>
              <button
                type="button"
                disabled={submittingReview}
                onClick={() => handleReviewSubmit("REJECTED")}
                className="inline-flex items-center gap-1.5 rounded-md bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-700 disabled:opacity-50"
              >
                <X className="h-4 w-4" />
                Reject Case
              </button>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
