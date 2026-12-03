import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Download,
  FileText,
  Play,
  Trash2,
  Upload,
} from "lucide-react";
import { apiClient, extractApiError } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import type {
  BackgroundReport,
  CandidateDocument,
  CandidateProfile,
  DocumentCategoriesResponse,
  ProcessingStatusResponse,
  VerificationRequest,
} from "../types/api";

export function CandidateDashboard() {
  const [profile, setProfile] = useState<CandidateProfile | null>(null);
  const [categories, setCategories] = useState<Record<string, string[]>>({});
  const [documents, setDocuments] = useState<CandidateDocument[]>([]);
  const [verifications, setVerifications] = useState<VerificationRequest[]>([]);
  const [reports, setReports] = useState<BackgroundReport[]>([]);
  const [extractionByDoc, setExtractionByDoc] = useState<
    Record<string, ProcessingStatusResponse>
  >({});

  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<{ type: "error" | "success"; text: string } | null>(
    null
  );

  // Profile form state
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [dob, setDob] = useState("");
  const [address, setAddress] = useState("");
  const [consentGiven, setConsentGiven] = useState(false);
  const [savingProfile, setSavingProfile] = useState(false);

  // Upload form state
  const [selectedCategory, setSelectedCategory] = useState("identity");
  const [selectedType, setSelectedType] = useState("pan_card");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [startingVerification, setStartingVerification] = useState(false);

  const loadWorkspace = async () => {
    setLoading(true);
    try {
      const [profRes, catRes, docsRes] = await Promise.all([
        apiClient.get<CandidateProfile>("/candidate/profile"),
        apiClient.get<DocumentCategoriesResponse>("/documents/categories"),
        apiClient.get<CandidateDocument[]>("/documents"),
      ]);
      const p = profRes.data;
      setProfile(p);
      setFullName(p.full_name);
      setPhone(p.phone || "");
      setDob(p.date_of_birth || "");
      setAddress(p.current_address || "");
      setConsentGiven(p.consent_given);

      setCategories(catRes.data.categories);
      const firstCat = Object.keys(catRes.data.categories)[0] || "identity";
      setSelectedCategory((prev) => (catRes.data.categories[prev] ? prev : firstCat));
      setDocuments(docsRes.data);

      const [verRes, repRes] = await Promise.all([
        apiClient.get<VerificationRequest[]>(`/verification/candidate/${p.id}`),
        apiClient.get<BackgroundReport[]>(`/reports/${p.id}`),
      ]);
      setVerifications(verRes.data);
      setReports(repRes.data);
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Failed to load dashboard") });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadWorkspace();
  }, []);

  useEffect(() => {
    const types = categories[selectedCategory] || [];
    if (types.length > 0 && !types.includes(selectedType)) {
      setSelectedType(types[0]);
    }
  }, [selectedCategory, categories, selectedType]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    setBanner(null);
    try {
      const res = await apiClient.put<CandidateProfile>("/candidate/profile", {
        full_name: fullName.trim(),
        phone: phone.trim() || null,
        date_of_birth: dob || null,
        current_address: address.trim() || null,
        consent_given: consentGiven,
        consent_purpose: "Employment background verification",
      });
      setProfile(res.data);
      setBanner({ type: "success", text: "Profile and consent preferences saved." });
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Failed to update profile") });
    } finally {
      setSavingProfile(false);
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setBanner({ type: "error", text: "Please select a PDF, PNG, or JPEG file." });
      return;
    }
    setUploading(true);
    setBanner(null);
    try {
      const form = new FormData();
      form.append("file", selectedFile);
      form.append("category", selectedCategory);
      form.append("document_type", selectedType);
      await apiClient.post("/upload-document", form);
      setSelectedFile(null);
      setBanner({ type: "success", text: "Document encrypted and uploaded." });
      await loadWorkspace();
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Document upload failed") });
    } finally {
      setUploading(false);
    }
  };

  const handleProcessDocument = async (docId: string) => {
    setBanner(null);
    try {
      const res = await apiClient.post<ProcessingStatusResponse>(
        `/process-document/${docId}`
      );
      setExtractionByDoc((prev) => ({ ...prev, [docId]: res.data }));
      setBanner({ type: "success", text: "OCR & structured extraction completed." });
      await loadWorkspace();
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Processing failed") });
    }
  };

  const handleDeleteDocument = async (docId: string) => {
    setBanner(null);
    try {
      await apiClient.delete(`/documents/${docId}`);
      setBanner({ type: "success", text: "Document deleted." });
      await loadWorkspace();
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Delete failed") });
    }
  };

  const handleStartVerification = async () => {
    setStartingVerification(true);
    setBanner(null);
    try {
      await apiClient.post("/verification/start", {});
      setBanner({ type: "success", text: "Background verification initiated." });
      await loadWorkspace();
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Failed to start verification") });
    } finally {
      setStartingVerification(false);
    }
  };

  const handleDownloadReport = async (report: BackgroundReport) => {
    try {
      const res = await apiClient.get<Blob>(`/reports/${report.id}/download`, {
        responseType: "blob",
      });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${report.report_number}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err, "Failed to download PDF") });
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-6xl p-6 text-sm text-slate-500">
        Loading candidate workspace...
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Candidate Verification Portal</h1>
        <p className="text-sm text-slate-500">
          Manage verification consent, upload encrypted documents, and track verification progress.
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

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Profile & Consent */}
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">Profile & Consent</h2>
          <form onSubmit={handleSaveProfile} className="mt-4 space-y-3">
            <div>
              <label htmlFor="prof-name" className="block text-xs font-medium text-slate-600">
                Full Name
              </label>
              <input
                id="prof-name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="prof-phone" className="block text-xs font-medium text-slate-600">
                  Phone
                </label>
                <input
                  id="prof-phone"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="prof-dob" className="block text-xs font-medium text-slate-600">
                  Date of Birth
                </label>
                <input
                  id="prof-dob"
                  type="date"
                  value={dob}
                  onChange={(e) => setDob(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>
            <div>
              <label htmlFor="prof-addr" className="block text-xs font-medium text-slate-600">
                Current Address
              </label>
              <textarea
                id="prof-addr"
                rows={2}
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <label className="flex items-start gap-2 rounded-md bg-slate-50 p-3 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={consentGiven}
                onChange={(e) => setConsentGiven(e.target.checked)}
                className="mt-0.5"
              />
              <span>
                I consent to encrypted storage, OCR extraction, and authorized third-party
                verification of my submitted documents for employment background screening.
              </span>
            </label>
            <button
              type="submit"
              disabled={savingProfile}
              className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              <CheckCircle2 className="h-4 w-4" />
              {savingProfile ? "Saving..." : "Save Profile & Consent"}
            </button>
          </form>
        </section>

        {/* Secure Document Upload */}
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">Upload Document</h2>
          <p className="mt-1 text-xs text-slate-500">
            Accepted formats: PDF, PNG, JPEG (max 10 MB). Stored encrypted at rest.
          </p>
          <form onSubmit={handleUpload} className="mt-4 space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="doc-cat" className="block text-xs font-medium text-slate-600">
                  Category
                </label>
                <select
                  id="doc-cat"
                  value={selectedCategory}
                  onChange={(e) => setSelectedCategory(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  {Object.keys(categories).map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="doc-type" className="block text-xs font-medium text-slate-600">
                  Document Type
                </label>
                <select
                  id="doc-type"
                  value={selectedType}
                  onChange={(e) => setSelectedType(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  {(categories[selectedCategory] || []).map((t) => (
                    <option key={t} value={t}>
                      {t.replace(/_/g, " ")}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div>
              <label htmlFor="doc-file" className="block text-xs font-medium text-slate-600">
                File
              </label>
              <input
                id="doc-file"
                type="file"
                accept=".pdf,.png,.jpg,.jpeg"
                onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                className="mt-1 block w-full text-sm text-slate-600 file:mr-3 file:rounded-md file:border-0 file:bg-indigo-50 file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-indigo-700"
              />
            </div>
            <button
              type="submit"
              disabled={uploading || !profile?.consent_given}
              className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Upload className="h-4 w-4" />
              {uploading ? "Uploading..." : "Upload Encrypted Document"}
            </button>
            {!profile?.consent_given && (
              <p className="text-xs text-amber-700">
                Grant verification consent in your profile before uploading documents.
              </p>
            )}
          </form>
        </section>
      </div>

      {/* Documents List */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-slate-900">Uploaded Documents</h2>
          <button
            type="button"
            onClick={handleStartVerification}
            disabled={startingVerification || documents.length === 0}
            className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {startingVerification ? "Running Checks..." : "Start Background Verification"}
          </button>
        </div>

        {documents.length === 0 ? (
          <p className="mt-4 text-sm text-slate-500">No documents uploaded yet.</p>
        ) : (
          <div className="mt-4 divide-y divide-slate-100">
            {documents.map((doc) => {
              const ext = extractionByDoc[doc.id]?.extracted_data;
              return (
                <div key={doc.id} className="py-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <FileText className="h-5 w-5 text-slate-400" />
                      <div>
                        <p className="text-sm font-medium text-slate-900">
                          {doc.original_filename}
                        </p>
                        <p className="text-xs text-slate-500">
                          {doc.category} / {doc.document_type.replace(/_/g, " ")} •{" "}
                          {Math.round(doc.file_size_bytes / 1024)} KB
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={doc.processing_status} />
                      <button
                        type="button"
                        onClick={() => handleProcessDocument(doc.id)}
                        className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Run OCR/AI
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteDocument(doc.id)}
                        aria-label={`Delete ${doc.original_filename}`}
                        className="rounded border border-rose-200 p-1.5 text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                  {ext && (
                    <div className="mt-2 rounded-md bg-slate-50 p-3 text-xs text-slate-700">
                      <span className="font-medium">Extracted (confidence {Math.round(ext.overall_confidence * 100)}%):</span>{" "}
                      {JSON.stringify(
                        Object.fromEntries(
                          Object.entries(ext.structured_payload).filter(([k]) => k !== "_meta")
                        )
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Verification Progress & Reports */}
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">Verification Progress</h2>
          {verifications.length === 0 ? (
            <p className="mt-3 text-sm text-slate-500">No verification runs started yet.</p>
          ) : (
            <div className="mt-4 space-y-4">
              {verifications.map((v) => (
                <div key={v.id} className="rounded-lg border border-slate-200 p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-mono text-slate-500">{v.id.slice(0, 8)}</span>
                    <div className="flex gap-2">
                      <StatusBadge status={v.overall_status} />
                      <StatusBadge status={v.admin_decision} />
                    </div>
                  </div>
                  {v.discrepancies.length > 0 && (
                    <p className="mt-2 text-xs text-rose-700">
                      {v.discrepancies.length} discrepancy(ies) flagged for review.
                    </p>
                  )}
                  {v.review_comments && (
                    <p className="mt-2 text-xs text-slate-600">
                      Admin note: {v.review_comments}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">Background Reports</h2>
          {reports.length === 0 ? (
            <p className="mt-3 text-sm text-slate-500">
              Reports appear once generated or approved by an administrator.
            </p>
          ) : (
            <div className="mt-4 space-y-3">
              {reports.map((r) => (
                <div
                  key={r.id}
                  className="flex items-center justify-between rounded-lg border border-slate-200 p-3"
                >
                  <div>
                    <p className="text-sm font-medium text-slate-900">{r.report_number}</p>
                    <StatusBadge status={r.admin_decision} />
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDownloadReport(r)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Download className="h-4 w-4" />
                    Download PDF
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
