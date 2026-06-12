# Edo Compliance Copilot

An AI-powered compliance gap analysis and consultation platform designed for Nigerian organizations. It helps public and private entities align their internal data protection policies and digital operations with official state and national regulations: the **Edo State Digital Policy**, the **Nigeria Data Protection Act (NDPA) 2023**, and the **Nigeria Data Protection Regulation (NDPR) 2019**.

***

### 📚 SYSTEM MANUAL & STEP-BY-STEP OPERATION
> **Please refer to the newly published [OPERATIONAL_GUIDE.md](./OPERATIONAL_GUIDE.md)** for an extensive, role-by-role overview. It details how to switch seed identities, configure state laws (Admin), register organizational policies (End User), execute automated audits, and export premium boardroom gap certificates instantly.

***

## 🌟 Key Features

Modern organizations in Nigeria face increasingly strict regulatory frameworks. Edo Compliance Copilot automates the expensive audit and guidance processes through interactive AI models:

*   **Policy Document Ingestion**: Upload internal organizational guidelines, operations manuals, or privacy policies in popular formats (PDF, DOCX).
*   **AI-Powered Gap Analysis**: Automatically extract policy commitments and cross-reference them with actual clauses in target Nigerian regulations (NDPA, NDPR, Edo State Digital Policy).
*   **Prioritized Action Items**: Generate graded recommendations classified by risk levels (**Critical**, **High**, **Medium**, **Low**), complete with legal citations and explicit remediation recipes.
*   **Context-Aware Q&A Chat**: Chat directly with your compliance documents and official legal frameworks under a Retrieval-Augmented Generation (RAG) framework producing precise citations.
*   **Professional Audit Reports**: Convert analytical results into boardroom-ready PDF audits, featuring visual summary matrices and prioritized checklists.
*   **Admin-Authorized Regulation Library**: Role-based environment letting administrative personnel maintain, update, and index official government policies.

---

## 🛠️ Tech Stack

Edo Compliance Copilot uses a modern, lightweight, highly interactive stack designed for speed and reliability:

*   **Backend Framework**: Python 3.11 with **Flask 3.x**
*   **Database & ORM**: **SQLAlchemy** with **SQLite** for robust development data management (fully migration-ready for PostgreSQL in production)
*   **Large Language Model Configuration**: **OpenAI GPT-4o API** via LangChain and Official native clients for highly structured schema-bound generation
*   **Vector Database & Retrieval**: Local **ChromaDB** for efficient storage and segment-level retrieval with metadata partition filtering
*   **Text Processing Engines**: **PyPDF2** / **pdfplumber** and **python-docx** for clean document parsing
*   **Frontend Design & Interactivity**: Heavy-duty, responsive and clean **Tailwind CSS (via CDN)** coupled with **HTMX** for seamless, single-page-like interactive updates without full page reloads
*   **PDF Generation**: **ReportLab** for programmatically drawing well-formatted, multi-page audit report assets
*   **Session & Account Security**: Role-based user authentication using **Flask-Login**

---

## 📋 Prerequisites

To run this platform locally, make sure your computer meets these requirements:

*   **Python**: Python 3.11 or greater
*   **API Key**: An active **OpenAI API Key** with access to GPT-4o and OpenAI Embeddings (`text-embedding-3-small` or `text-embedding-ada-002`)
*   **System Libraries**: Platform-independent PDF reading libraries (ReportLab relies on standard image dependencies if using logos; standard python package managers handle these automatically)

---

## 🎯 Step-by-Step Installation

Follow these steps to instantiate the environment:

### 1. Clone or Extract the Project
Make sure the workspace structure matches the default layout. Open your terminal in the directory containing the project:

```bash
cd edo-compliance-copilot
```

### 2. Set Up a Virtual Environment 
Creating a virtual environment ensures Python packages are isolated from global workspace packages:

```bash
# On macOS and Linux:
python3 -m venv venv
source venv/bin/activate

# On Windows (Command Prompt):
python -m venv venv
venv\Scripts\activate.bat

# On Windows (PowerShell):
venv\Scripts\Activate.ps1
```

### 3. Install Dependencies
Install all relevant third-party packages mapped in `requirements.txt`:

```bash
pip install -r requirements.txt
```

### 4. Database Setup & Initialization
Since SQLAlchemy auto-generates tables if they do not exist, run the local deployment script once to instantiate the SQLite databases and set up local uploads folders:

```bash
python run.py
```
*Note: This script will auto-create the `database.db` file and the `uploads/` directory on its initial launch.*

---

## ⚙️ Running Locally

1.  Copy the example workspace configuration file to make sure your local environment variables are properly mapped:
    ```bash
    cp .env.example .env
    ```
2.  Open your newly created `.env` file and replace the placeholder values with your actual secrets (especially your `OPENAI_API_KEY`):
    ```env
    OPENAI_API_KEY=sk-proj-...
    SECRET_KEY=generate-a-secure-random-passphrase-here
    FLASK_ENV=development
    ```
3.  Launch the local development server:
    ```bash
    python run.py
    ```
4.  Open your internet browser and navigate to the application:
    ```
    http://localhost:3000
    ```

---

## 🚀 How to Deploy

This application is fully production-configured and container-ready using **wsgi.py** and **Gunicorn**.

### Deploying to Render
1.  **Create a Web Service**: Connect your GitHub repository to Render.
2.  **Runtime**: Select `Python 3` as your runtime environment.
3.  **Build Command**:
    ```bash
    pip install -r requirements.txt
    ```
4.  **Start Command**:
    ```bash
    gunicorn wsgi:app --bind 0.0.0.0:3000
    ```
5.  **Environment Variables**: Add your `OPENAI_API_KEY`, `SECRET_KEY`, and set `DATABASE_URL` (if upgrading to Render's managed PostgreSQL databases).

### Deploying to Railway
1.  Add a new web service pulled from your code repository.
2.  Railway will automatically detect the Python environment and build using the configurations defined in `requirements.txt`.
3.  Add the PORT environment variable mapping to `3000`.

---

## 📁 Project Structure

```
edo-compliance-copilot/
├── .env.example                     # Environment template file
├── .gitignore                       # Ignored development scripts and secrets
├── requirements.txt                 # Manifest of Python dependencies
├── run.py                           # Development entrypoint
├── wsgi.py                          # Production WSGI server runner
├── config.py                        # Flask environment configurations
├── instance/                        # SQLite local db instances
│   └── database.db                  # Autogenerated SQLite database file
├── uploads/                         # Temporary storage for analyzed documents
├── app/
│   ├── __init__.py                  # Flask app factory & blueprint setup
│   ├── models.py                    # Database models (User, Document, etc.)
│   ├── static/
│   │   └── css/
│   │       └── custom.css           # Custom CSS for design adjustments
│   ├── templates/
│   │   ├── base.html                # General shell with modern layouts
│   │   ├── index.html               # Main landing & benefits page
│   │   ├── pricing.html             # Package and license tiers
│   │   ├── auth/
│   │   │   ├── login.html           # Authentication pages
│   │   │   └── register.html
│   │   ├── upload/
│   │   │   └── index.html           # Document loader workspace
│   │   ├── chat/
│   │   │   └── index.html           # RAG interactive console
│   │   ├── analysis/
│   │   │   ├── form.html            # Gap analyzer initiation panel
│   │   │   └── report.html          # Interactive gap report & download button
│   │   └── admin/
│   │       └── regulations.html     # Administration control deck
│   └── services/
│       ├── document_parser.py       # Engine to parse PDFs & Word Docs
│       ├── vector_store.py          # ChromaDB interaction vector library
│       ├── rag_engine.py            # AI context builder & citing responder
│       ├── gap_analyzer.py          # Gap extraction & prioritized analyzer
│       └── pdf_generator.py         # Advanced ReportLab styling reporting tool
└── tests/
    └── test_basic.py                # Core application system tests
```
