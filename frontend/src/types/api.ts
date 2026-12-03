export type UserRole = "candidate" | "admin";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface CandidateProfile {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  phone: string | null;
  date_of_birth: string | null;
  current_address: string | null;
  consent_given: boolean;
  consent_purpose: string | null;
  consent_timestamp: string | null;
  retention_until: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentCategoriesResponse {
  categories: Record<string, string[]>;
  allowed_extensions: string[];
  max_upload_size_bytes: number;
}

export interface CandidateDocument {
  id: string;
  candidate_id: string;
  category: string;
  document_type: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_checksum: string;
  storage_backend: string;
  processing_status: string;
  processing_error: string | null;
  is_encrypted: boolean;
  celery_task_id: string | null;
  uploaded_at: string;
  retention_until: string | null;
}

export interface ExtractedData {
  id: string;
  document_id: string;
  candidate_id: string;
  detected_document_type: string;
  structured_payload: Record<string, unknown>;
  field_confidences: Record<string, number>;
  overall_confidence: number;
  uncertain_fields: string[];
  needs_manual_review: boolean;
  source_reference: string;
  extraction_model: string | null;
  extracted_at: string;
}

export interface ProcessingStatusResponse {
  document_id: string;
  processing_status: string;
  processing_error: string | null;
  celery_task_id: string | null;
  extracted_data: ExtractedData | null;
}

export interface VerificationEvidence {
  id: string;
  source_name: string;
  source_type: string;
  reference_id: string | null;
  evidence_summary: Record<string, unknown>;
  is_authoritative: boolean;
  collected_at: string;
}

export interface VerificationResult {
  id: string;
  document_id: string | null;
  category: string;
  check_type: string;
  status: string;
  provider_name: string | null;
  confidence_score: number | null;
  verified_at: string | null;
  evidence_items: VerificationEvidence[];
}

export interface Discrepancy {
  id: string;
  document_id: string | null;
  field_name: string;
  submitted_value: string | null;
  extracted_value: string | null;
  verified_value: string | null;
  evidence_source: string;
  severity: string;
  explanation: string;
  is_resolved: boolean;
  resolution_note: string | null;
}

export interface VerificationRequest {
  id: string;
  candidate_id: string;
  overall_status: string;
  admin_decision: string;
  review_comments: string | null;
  reviewed_at: string | null;
  started_at: string;
  completed_at: string | null;
  celery_task_id: string | null;
  results: VerificationResult[];
  discrepancies: Discrepancy[];
}

export interface BackgroundReport {
  id: string;
  verification_request_id: string;
  candidate_id: string;
  report_number: string;
  admin_decision: string;
  report_summary: Record<string, unknown>;
  generated_at: string;
}

export interface AdminDashboardStats {
  total_candidates: number;
  total_documents: number;
  total_verification_requests: number;
  pending_verifications: number;
  discrepancy_cases: number;
  manual_review_cases: number;
  approved_cases: number;
  rejected_cases: number;
}

export interface AdminCandidateSummary {
  candidate_id: string;
  user_id: string;
  full_name: string;
  email: string;
  phone: string | null;
  consent_given: boolean;
  document_count: number;
  latest_verification_id: string | null;
  latest_verification_status: string | null;
  latest_admin_decision: string | null;
  created_at: string;
}
