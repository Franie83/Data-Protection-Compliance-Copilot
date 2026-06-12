# Edo Compliance Copilot — Operational Overview & User Manual

Welcome to the **Edo Compliance Copilot** operational overview. This manual provides a direct, step-by-step checklist and action-oriented guide designed to assist both **Administrators** and **End Users** in navigating, auditing, and administering the compliance ecosystem. 

---

## 🔑 1. Quick Access Credentials
The system has been seeded with standard compliance roles. You can easily switch between identities on the dashboard:

| Active Role | Seeded Email Credentials | Purpose / Operations |
| :--- | :--- | :--- |
| **⚖️ System Admin** | `admin@edocompliance.gov.ng` | Formulates legal standard baselines, manages users, preloads testing corpora |
| **🏢 End User** | `officer@bendelcorp.com.ng` | Submits organizational bylaws drafts, operates audits, downloads PDF reports |

---

## ⚙️ 2. Administrator Operations Room
Administrators represent the regulating authorities at the **Edo State Digital Innovation Agency**. Admins control the statutory baselines that evaluate all incoming documents.

### Step 1: Manage & Formulate Official Regulations
*   **Action**: Go to the **File Management** tab and toggle the switch to **⚖️ Configure Regulations Data**.
*   **Execution**:
    1.  Select the **Target Regulatory Framework** (e.g., *Nigeria Data Protection Act (NDPA) 2023*, *Nigeria Data Protection Regulation (NDPR) 2019*, or *Edo State Digital Policy*).
    2.  Set the **Document Reference Identifier** (e.g. `nigeria_data_protection_act_2023.txt`).
    3.  Enter or paste the official state regulatory clauses in the **Official Guidelines Clauses** area. 
        *   *Crucial Rules*: Write each clause as a distinct paragraph separated by a blank double-newline. The system automatically splits these paragraphs into discrete vectors and indexes them into the RAG database dynamically.
    4.  Click **Upload & Synchronize Guidelines** with emerald-colored action buttons.
*   **Result**: Instantly updates the official legal baselines. Subsequent audit comparisons and dynamic chat queries use these new clauses in real-time.

### Step 2: Manage Preloaded Corporate Sandbox Drafts
*   **Action**: Toggle the administrator sub-tab to **🏢 Corporate Dummy Drafts**.
*   **Execution**:
    1.  Provide a sandbox draft filename (e.g., `sample_ndpr_gap_draft.docx`).
    2.  Either fill the text with a mock privacy statement, or **leave it completely empty** to evaluate how the system flags a 0% compliance score for missing statutory commitment fields.
    3.  Click **Save Sandbox Draft Document**.

### Step 3: Global User State Audits
*   **Action**: Head to the **Manage All Users** panel.
*   **Execution**: 
    - Assess active organizations and user roles. 
    - Review active compliance officer desks registered on the system.

---

## 🏢 3. End User (Organization Compliance Officer) Operations
Standard users act as data protection officers representing private and public institutions operating inside Edo State. Their goal is to audit corporate policies and patch identified security compliance gaps.

### Step 1: Securely Register Corporate Policies
*   **Action**: Navigate to the **File Management** page.
*   **Execution**:
    1.  The workspace acts as your private **Compliance Officer Desk**.
    2.  Set an descriptive filename in the **File Identifier Name** box (e.g., `bendel_logistics_privacy_v1.docx`).
    3.  Write or paste your exact company privacy notice, guidelines, employee manual, or bylaws in the text submission window.
        *   *To measure extreme compliance gaps*: Submit a completely **blank draft** to verify remediation instructions and see a mock 0% score checklist are generated.
    4.  Click **Save Organization Policy**.

### Step 2: Run Comparative AI Gap Analysis
*   **Action**: Switch tabs to **AI Comparative Audit**.
*   **Execution**:
    1.  Choose your newly uploaded organization file under **1. Choose Saved Corporate Policy File**.
    2.  Choose the statutory system under **2. Choose Assessment Framework Reference** (*Edo State Digital Policy*, *NDPA 2023*, or *NDPR 2019*).
    3.  Click the emerald button labeled: **Execute Comparative Alignment Check →**.
*   **Result**: The server proxies secure structured schemas to Gemini's AI engines, evaluating omissions and creating interactive gap-checking structures instantly.

### Step 3: Print and Save Compliance Certificates (PDF)
*   **Action**: Download the boardroom-ready verification certificate generated on successful audits.
*   **Execution**:
    1.  On the audit results pane, locate the dark **Boardroom Quality Report Configured** action banner above the double-framed compliance certificate.
    2.  Click the emerald action button labeled **Download Option (PDF)**.
*   **Result**: High-fidelity vector elements, official authorization seals, exact overall percentage scores, and prioritized step-by-step remediation roadbars are compiled of pristine resolution and downloaded directly to your computer as a `.pdf` document.

### Step 4: Interact with the RAG Chat Consultant
*   **Action**: Choose the **RAG Chat Consultant** tab.
*   **Execution**:
    - Type direct natural language questions regarding your policy's alignment or general Nigerian laws.
    - Ask: *"Does our submitted policy satisfy NDPR 2019 guidelines regarding licensed annual DPCO engagement?"*
    - The dynamic assistant queries the custom vector store of official regulations, printing structured responses matching exact clause numbers.

### Step 5: Draft Operational Code via the Python Desk
*   **Action**: Choose the **Python Code Desk** block.
*   **Execution**:
    - Build operational check scripts or format policy templates immediately.
    - Test simple compliance validation schemas inline with immediate evaluations.

---

## 🏆 4. Immediate Compliance Roadmap Guidelines
When an organization finishes checks, follow this step-by-step workflow to correct deficiencies:
1.  **Critical Risks First**: Sort through current remediation roadmaps, isolating any **Critical** or **High** risk gaps (e.g., *Absence of direct data controllers contacts*, *Omitted DPCO audit mandates*).
2.  **Generate Corrections**: Use the precise **Prescribed Remediation Action Plan** text compiled in the PDF report to write new sections for your manual.
3.  **Audit Reinforcement**: Re-upload the newly revised policy files and run the **Comparative Alignment Check** again to verify your compliance index improves.
