import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { apiClient } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { AuthProvider } from "../context/AuthContext";
import { AdminDashboard } from "../pages/AdminDashboard";
import { CandidateDashboard } from "../pages/CandidateDashboard";
import { LoginPage } from "../pages/LoginPage";
import { RegisterPage } from "../pages/RegisterPage";

vi.mock("../api/client", async () => {
  const actual = await vi.importActual<typeof import("../api/client")>("../api/client");
  return {
    ...actual,
    apiClient: {
      ...actual.apiClient,
      get: vi.fn(),
      post: vi.fn(),
      put: vi.fn(),
      delete: vi.fn(),
    },
  };
});

describe("Frontend core components and dashboards", () => {
  it("renders status badges with readable labels", () => {
    render(<StatusBadge status="PENDING_VERIFICATION" />);
    expect(screen.getByText("PENDING VERIFICATION")).toBeInTheDocument();
  });

  it("renders login form with email and password fields", () => {
    vi.mocked(apiClient.get).mockRejectedValue(new Error("no session"));
    render(
      <MemoryRouter>
        <AuthProvider>
          <LoginPage />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(screen.getByRole("heading", { name: /sign in/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/email/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/password/i)).toBeInTheDocument();
  });

  it("renders candidate registration form", () => {
    vi.mocked(apiClient.get).mockRejectedValue(new Error("no session"));
    render(
      <MemoryRouter>
        <AuthProvider>
          <RegisterPage />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(
      screen.getByRole("heading", { name: /candidate registration/i })
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/full name/i)).toBeInTheDocument();
  });

  it("renders candidate dashboard workspace from API data", async () => {
    vi.mocked(apiClient.get).mockImplementation((url: string) => {
      if (url === "/candidate/profile") {
        return Promise.resolve({
          data: {
            id: "cand-1",
            user_id: "user-1",
            email: "candidate@example.com",
            full_name: "Synthetic Candidate",
            phone: null,
            date_of_birth: null,
            current_address: null,
            consent_given: true,
            consent_purpose: "Employment background verification",
            consent_timestamp: null,
            retention_until: null,
            created_at: "2026-12-03T00:00:00Z",
            updated_at: "2026-12-03T00:00:00Z",
          },
        });
      }
      if (url === "/documents/categories") {
        return Promise.resolve({
          data: {
            categories: { identity: ["pan_card", "aadhaar_card"] },
            allowed_extensions: [".pdf", ".png", ".jpg", ".jpeg"],
            max_upload_size_bytes: 10485760,
          },
        });
      }
      return Promise.resolve({ data: [] });
    });

    render(
      <MemoryRouter>
        <CandidateDashboard />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /candidate verification portal/i })
      ).toBeInTheDocument();
    });
    expect(screen.getByDisplayValue("Synthetic Candidate")).toBeInTheDocument();
  });

  it("renders admin dashboard statistics and candidates table", async () => {
    vi.mocked(apiClient.get).mockImplementation((url: string) => {
      if (url === "/admin/dashboard") {
        return Promise.resolve({
          data: {
            total_candidates: 4,
            total_documents: 7,
            total_verification_requests: 3,
            pending_verifications: 2,
            discrepancy_cases: 1,
            manual_review_cases: 1,
            approved_cases: 1,
            rejected_cases: 0,
          },
        });
      }
      if (url === "/admin/candidates") {
        return Promise.resolve({
          data: [
            {
              candidate_id: "cand-1",
              user_id: "user-1",
              full_name: "Synthetic Candidate",
              email: "cand@example.com",
              phone: null,
              consent_given: true,
              document_count: 2,
              latest_verification_id: "ver-1",
              latest_verification_status: "PENDING_VERIFICATION",
              latest_admin_decision: "MANUAL_REVIEW_REQUIRED",
              created_at: "2026-12-03T00:00:00Z",
            },
          ],
        });
      }
      return Promise.resolve({ data: [] });
    });

    render(
      <MemoryRouter>
        <AdminDashboard />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(
        screen.getByRole("heading", {
          name: /administrator review & compliance console/i,
        })
      ).toBeInTheDocument();
    });
    expect(screen.getByText("Synthetic Candidate")).toBeInTheDocument();
  });
});
