# Data Protection Compliance Copilot (DPCC)

DPCC is being redeveloped as a compliance assessment and guidance platform for Nigerian organisations.

## Regulatory scope

The assessment benchmark is limited to:

- **Nigeria Data Protection Act 2023 (NDPA 2023)**
- **Nigeria Data Protection Commission General Application and Implementation Directive 2025 (GAID 2025)**

The Nigeria Data Protection Regulation 2019 and the Edo State Digital Policy are not assessment benchmarks for this product. Legal findings must be grounded in the applicable NDPA and GAID provisions. Where the source material does not support a legal citation, the system must disclose that limitation rather than invent a reference.

## Target architecture

- React 19, TypeScript and Vite frontend.
- Flask REST backend.
- PostgreSQL with SQLAlchemy and Flask-Migrate/Alembic.
- OpenAI and Google Gemini provider adapters.
- PDF, DOCX, XLSX, XLS and CSV ingestion, with OCR for scanned PDFs.
- ChromaDB retrieval in the initial implementation.
- ReportLab-generated assessment reports.
- Paystack payment processing.
- Render deployment with durable object storage for uploaded files and regulatory source documents.

The repository contains legacy React/Express and Flask components. Their consolidation is in progress; the target architecture above must not be interpreted as a statement that every feature is already implemented or production-ready.

## Current implementation status

The redevelopment branch is `redevelopment/react-flask-unified`.

Completed foundation work includes:

- Environment-based Flask configuration, PostgreSQL URL support and production secret validation.
- Flask application factory and Flask-Migrate registration.
- Removal of automatic schema creation and hardcoded demonstration-account seeding from application startup.
- Dependency declarations for Gemini, OpenAI, migrations, OCR, spreadsheets and S3-compatible storage.
- Document parsing for PDF, DOCX, XLSX, XLS and CSV, including OCR fallback for scanned PDF pages.

Still required before production deployment includes regulatory versioning and approval workflows, organisation and policy-type data models, missing-policy zero-score assessments, secure authentication and authorisation review, AI provider adapters and grounded legal retrieval, Paystack verification, persistent object storage integration, deployment configuration, migrations and comprehensive automated tests.

## Local development

Use Python 3.12 for the initial redevelopment environment. Create and activate a virtual environment from the repository root.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set a long, unique `SECRET_KEY`. Add valid AI API keys only when testing AI features. Do not commit `.env` or real credentials.

For scanned-PDF OCR, install the Tesseract OCR application separately and ensure its executable is available on the system PATH. If it is not on PATH, set `TESSERACT_CMD` in `.env`.

### Start the Flask development server

```powershell
python run.py
```

The default address is `http://127.0.0.1:5000`.

### Database migrations

Schema changes are managed through Flask-Migrate. The application no longer creates or modifies database tables automatically at startup.

The repository includes a Flask-Migrate/Alembic environment. Generate the first redevelopment migration from the current models:

```powershell
flask --app run db migrate -m "Initial DPCC redevelopment schema"
```

Review the generated migration under `migrations/versions/` carefully before applying it. For an existing database, take and verify a backup first. Then apply the reviewed migration:

```powershell
flask --app run db upgrade
```

Do not run `db init` because the migration environment is already present. Production deployments must apply reviewed migrations as a deliberate release step. See [migrations/README](./migrations/README) for details.

### Tests

Run the current test suite with:

```powershell
python -m unittest discover -s tests -v
```

The existing tests are a small baseline and do not yet provide comprehensive security, regulatory, payment or end-to-end coverage.

## Deployment status

**Do not deploy this redevelopment branch to production yet.** Production deployment requires the remaining security, migration, durable-storage, OCR system-package, payment, regulatory-versioning and end-to-end validation work to be completed.

When deployment is approved, the intended hosting platform is Render with managed PostgreSQL. Do not use Render's ephemeral filesystem for durable organisation documents, regulatory source files, reports or certificates. Configure an appropriate persistent disk or S3-compatible object-storage service first.

## Security and secrets

- Never commit `.env`, API keys, Paystack credentials, database passwords or production secret keys.
- Do not create shared default administrator credentials.
- Do not expose raw exception details, database connection strings or uploaded source documents to unauthorised users.
- Preserve historical assessments and regulatory source versions; do not silently replace active legal instruments.
