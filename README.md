# Background Verification AI Agent

Production-oriented AI-powered Background Verification Platform built with **FastAPI**, **PostgreSQL (Neon-ready) + Alembic**, **Celery + Redis**, **ReportLab**, and a **React + TypeScript + Vite + Tailwind CSS** frontend.

## Architecture Overview

```text
agent/
├── main.py                      # FastAPI app factory, CORS, exception handlers, router mounting
├── cli.py                       # Admin provisioning & retention purge CLI
├── system_prompt.txt            # Untrusted-document isolation prompt for AI extraction
├── api/
│   ├── deps.py                  # JWT auth, RBAC guards, candidate lookup, sliding-window rate limiter
│   └── routes/                  # auth, candidate, documents, processing, verification, reports, admin
├── core/
│   ├── config.py                # Pydantic settings, DB normalization, configurable document categories
│   ├── enums.py                 # Lifecycle, verification, admin decision, and discrepancy enums
│   ├── exceptions.py            # Sanitized domain exception hierarchy
│   ├── logging.py               # PII & credential redaction filters (Aadhaar, PAN, DB creds)
│   └── security.py              # Bcrypt hashing, PyJWT tokens, Fernet encryption, rate limiter
├── database/                    # SQLAlchemy 2 engine, cached sessionmaker, Base/mixins
├── models/                      # 11 normalized ORM tables (users..audit_logs, checks, discrepancies)
├── schemas/                     # Pydantic v2 request/response contracts
├── agents/                      # Modular AI agents (classification, extraction, validation, discrepancy, report)
├── integrations/                # Authorized verification provider adapters (identity/PAN/Aadhaar, edu, emp)
├── services/                    # Audit, encrypted storage (local + S3), document, OCR, extraction, verification, PDF
└── workers/                     # Celery app & idempotent Redis-backed background tasks
frontend/                        # React + Vite + TypeScript + Tailwind CSS candidate & admin dashboards
alembic/                         # Database schema migrations (0001, 0002)
tests/                           # Pytest suite using synthetic fixtures only
```

## Key Security & Compliance Guarantees

- **No Fake Verifications**: Extracted document fields are never marked `VERIFIED` on their own. When no authorized provider is configured, checks return `PENDING_VERIFICATION`; external timeouts/failures return `UNABLE_TO_VERIFY`.
- **Human-in-the-Loop Decisions**: AI and OCR never make adverse employment decisions; final `APPROVED` / `REJECTED` decisions require an authenticated `admin`.
- **Untrusted Document Isolation**: OCR text is delimited inside `<untrusted_document_content>` with prompt-injection marker filtering.
- **Encryption & PII Masking**: Uploaded documents are validated (extension, MIME, magic bytes, PDF/image integrity, size cap), hashed (SHA-256), encrypted at rest with Fernet, and never exposed via public URLs. Aadhaar and PAN values are masked in logs, API responses, and PDF reports.
- **Consent & Retention**: Candidate consent timestamp and retention window (`DOCUMENT_RETENTION_DAYS`) are enforced before document uploads and external checks.

## Backend Setup

1. Activate the virtual environment and install dependencies:
   ```bash
   source venv/bin/activate
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and configure `DATABASE_URL` (e.g., Neon PostgreSQL), `JWT_SECRET_KEY`, `DOCUMENT_ENCRYPTION_KEY`, and `REDIS_URL`.
3. Run database migrations:
   ```bash
   alembic upgrade head
   ```
4. Provision an administrator account:
   ```bash
   python -m agent.cli create-admin --email admin@company.example --password "StrongAdminPassword!" --full-name "Compliance Admin"
   ```
5. Start the FastAPI server:
   ```bash
   uvicorn agent.main:app --reload
   ```
6. (Optional) Start the Celery worker for async background processing:
   ```bash
   celery -A agent.workers.celery_app worker --loglevel=info
   ```

## Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

## Running Tests

Backend tests (uses isolated temporary SQLite databases and synthetic in-memory documents):
```bash
pytest -v
```

Frontend tests and production build:
```bash
cd frontend
npm test
npm run build
```
