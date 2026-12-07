import express from "express";
import path from "path";
import { GoogleGenAI, Type } from "@google/genai";
import { createServer as createViteServer } from "vite";
import dotenv from "dotenv";

dotenv.config();

const app = express();
const PORT = 3000;

app.use(express.json({ limit: "20mb" }));

// Forward session and administrator API traffic to the authoritative Flask service.
// Required in production, where Express serves the built React application.
const flaskApiBaseUrl = (process.env.FLASK_API_URL || "http://127.0.0.1:5000").replace(/\/+$/, "");

app.use(
  ["/api/auth", "/api/admin", "/api/regulations", "/api/documents", "/api/organization", "/api/assessments", "/api/payments"],
  async (req, res) => {
  try {
    const targetUrl = new URL(req.originalUrl, flaskApiBaseUrl);
    const headers: Record<string, string> = {};
    for (const headerName of ["cookie", "x-csrf-token", "content-type", "content-length", "accept"]) {
      const headerValue = req.headers[headerName];
      if (typeof headerValue === "string") headers[headerName] = headerValue;
    }
    // Replace, never trust, a browser-supplied forwarding header. Flask uses
    // this socket peer address to keep development quick-login local-only.
    headers["x-forwarded-for"] = req.socket.remoteAddress || "";

    const requestOptions: RequestInit = {
      method: req.method,
      headers,
      redirect: "manual",
    };

    if (req.method !== "GET" && req.method !== "HEAD" && req.body !== undefined) {
      requestOptions.body = JSON.stringify(req.body);
      headers["content-type"] = "application/json";
    } else if (
      req.method !== "GET" &&
      req.method !== "HEAD" &&
      typeof req.headers["content-type"] === "string" &&
      req.headers["content-type"].toLowerCase().startsWith("multipart/form-data")
    ) {
      // Preserve multipart uploads as a stream so Flask receives the original
      // boundary and file bytes instead of an empty JSON body.
      requestOptions.body = req as any;
      (requestOptions as RequestInit & { duplex: "half" }).duplex = "half";
    }

    const upstream = await fetch(targetUrl, requestOptions);
    const setCookie = (upstream.headers as Headers & { getSetCookie?: () => string[] }).getSetCookie?.() || [];
    if (setCookie.length > 0) res.setHeader("set-cookie", setCookie);

    const contentType = upstream.headers.get("content-type");
    if (contentType) res.setHeader("content-type", contentType);
    const cacheControl = upstream.headers.get("cache-control");
    if (cacheControl) res.setHeader("cache-control", cacheControl);

    const responseBody = Buffer.from(await upstream.arrayBuffer());
    res.status(upstream.status).send(responseBody);
  } catch (error) {
    console.error("[Flask API Proxy] Request failed:", error);
    res.status(502).json({ error: "The Flask authentication service is unavailable." });
  }
});


// Initialize the official Gemini Client on the server side
const ai = new GoogleGenAI({
  apiKey: process.env.GEMINI_API_KEY,
  httpOptions: {
    headers: {
      "User-Agent": "aistudio-build",
    },
  },
});

// ==========================================
// DYNAMIC REFERENCE REGULATORY CLAUSES
// Used to provide immediate high-fidelity RAG matching for the live React client!
// ==========================================
let LAWS_DATABASE = {
  edo_digital: [
    "Edo State Digital Policy Clause 1: Citizen records and digital registries must be compiled locally and stored in public authorized server partitions conforming to local clearance directives.",
    "Edo State Digital Policy Clause 4: Transmitting state metadata or datasets to non-approved third party clouds outside State command centers is restricted without administrative security clearances.",
    "Edo State Digital Policy Clause 7: Ministries, Departments, and Agencies (MDAs) of Edo State must run security assessment logs bi-annually and submit results to the State Digital Innovation Agency.",
    "Edo State Digital Policy Clause 12: Citizen digital services must feature a plain-language summary of data storage duration, right to erasure, and contact coordinates for state privacy representatives."
  ],
  ndpa_2023: [
    "NDPA 2023 Section 24: Personal data processing must be grounded on explicit lawful bases: clear consent of the data subject, contractual necessity, statutory obligations, or legitimate interests mapped and logged prior to ingestion.",
    "NDPA 2023 Section 34: Data controllers of major importance must officially appoint a qualified Data Protection Officer (DPO) domiciled in Nigeria, registering their identity with the Commission.",
    "NDPA 2023 Section 37: Prior to launching high-risk workflows, controllers must carry out a formal Data Protection Impact Assessment (DPIA) documenting security buffers and submitting studies to the NDPC.",
    "NDPA 2023 Section 30: Data subjects are fully entitled to obtain details of processing, object to profiling, request correction of inaccurate metadata, and withdraw consent freely at any given time."
  ],
  ndpr_2019: [
    "NDPR 2019 Regulation 2.5: Any organization collecting or processing personal data must publish a clear, conspicuous Public Privacy Policy detailing descriptions of information collected, third party shares, and contact details of the controller.",
    "NDPR 2019 Regulation 2.10: Data controllers must submit an annual compliance audit report prepared by a licensed Data Protection Compliance Organization (DPCO) to NITDA/NDPC, detailing control effectiveness.",
    "NDPR 2019 Regulation 2.9: Data controllers must implement secure encryption standards, access controls, firewalls, and staff data privacy training routines, making safety breaches immediately reportable."
  ]
};

let LAWS_METADATA = {
  edo_digital: {
    filename: "Official State Digital Policy Guide",
    uploadedAt: "June 11, 2026 (Seeded Default)",
    clauseCount: 4
  },
  ndpa_2023: {
    filename: "Nigeria Data Protection Act 2023 (Official PDF)",
    uploadedAt: "June 11, 2026 (Seeded Default)",
    clauseCount: 4
  },
  ndpr_2019: {
    filename: "Nigeria Data Protection Regulation 2019 (Official Gazette)",
    uploadedAt: "June 11, 2026 (Seeded Default)",
    clauseCount: 3
  }
};

// ==========================================
// FULL-STACK LIVE API ENDPOINTS
// ==========================================

// User accounts are managed exclusively by Flask and its SQLAlchemy database.

let documents: any[] = [
  {
    id: 1,
    filename: "sample_privacy_draft.docx",
    status: "processed",
    uploadedAt: "June 11, 2026",
    content: "Our organization collects user email addresses and phone numbers. We store these records in general shared cloud buckets. We do not currently have an appointed Data Protection Officer. We update policies infrequently, and we share information with marketing partners to optimize user acquisition. No formal encryption policies or DPIAs are organized at this stage."
  }
];

let conversations: any[] = [];
let chats: any[] = [];
let audits: any[] = [];

// ==========================================
// USER MANAGEMENT ENDPOINTS (ADMIN CONTROL)
// ==========================================
app.get("/api/health", (req, res) => {
  res.json({ status: "alive", system: "Edo Compliance Copilot Node Service" });
});

// ==========================================
// REGULATORY GUIDELINE CONFIGURATION (ADMIN CONTROL)
// ==========================================
app.get("/api/regulations", (req, res) => {
  res.json({
    database: LAWS_DATABASE,
    metadata: LAWS_METADATA
  });
});

app.post("/api/regulations", (req, res) => {
  const { framework, content, filename } = req.body;
  
  if (!framework || !content) {
    return res.status(400).json({ error: "Both framework identifier and text content are required." });
  }

  if (!LAWS_DATABASE.hasOwnProperty(framework)) {
    return res.status(400).json({ error: "Invalid framework identifier. Use: 'edo_digital', 'ndpa_2023', or 'ndpr_2019'." });
  }

  // Parse regulatory guidelines by sections/paragraphs
  const trimmed = content.trim();
  let clauses = trimmed.split(/\n\n+/).map((s: string) => s.trim()).filter((s: string) => s.length > 0);
  if (clauses.length <= 1) {
    clauses = trimmed.split(/\n+/).map((s: string) => s.trim()).filter((s: string) => s.length > 0);
  }

  if (clauses.length === 0) {
    return res.status(400).json({ error: "Unable to parse any clauses or lines from the provided document content." });
  }

  // Overwrite database slot
  LAWS_DATABASE[framework as keyof typeof LAWS_DATABASE] = clauses;
  LAWS_METADATA[framework as keyof typeof LAWS_METADATA] = {
    filename: filename || `custom_regulatory_policy_${framework === 'edo_digital' ? 'edo' : framework}.txt`,
    uploadedAt: new Date().toLocaleDateString() + " " + new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    clauseCount: clauses.length
  };

  res.json({
    success: true,
    framework,
    clauses,
    metadata: LAWS_METADATA[framework as keyof typeof LAWS_METADATA]
  });
});

// 1. Live file uploads endpoint
app.post("/api/documents", (req, res) => {
  const { filename, content } = req.body;
  if (!filename) {
    return res.status(400).json({ error: "Filename is required." });
  }

  // Content might be empty or blank, which we allow explicitly
  const safeContent = (content || "").trim();

  const newDoc = {
    id: Date.now(),
    filename,
    status: "processed",
    uploadedAt: new Date().toLocaleDateString(),
    content: safeContent
  };
  documents.push(newDoc);
  res.status(201).json(newDoc);
});

app.get("/api/documents", (req, res) => {
  res.json(documents);
});

app.delete("/api/documents/:id", (req, res) => {
  const docId = parseInt(req.params.id);
  documents = documents.filter(d => d.id !== docId);
  res.json({ success: true });
});

// 2. Real-world comparative AI gap analysis route using Gemini 3.5 API
app.post("/api/analyze", async (req, res) => {
  const { documentId, framework } = req.body;
  const doc = documents.find(d => d.id === parseInt(documentId));

  if (!doc) {
    return res.status(404).json({ error: "Selected policy document not found." });
  }

  const targetFramework = framework || "ndpa_2023";
  const associatedRegulations = LAWS_DATABASE[targetFramework as keyof typeof LAWS_DATABASE] || LAWS_DATABASE.ndpa_2023;
  const regulationsString = associatedRegulations.join("\n\n");

  const isBlankPolicy = doc.content.trim().length === 0;
  const evaluationContent = isBlankPolicy 
    ? `=== THE CORPORATE POLICY SUBMITTED IS COMPLETELY EMPTY AND BLANK ===
This means the organization has configured ZERO compliance safeguards.
Please mark their 'overall_score' as 0 out of 100 on the performance certificate.
Flag EVERY SINGLE statutory clause as an outstanding compliance Gap with Critical priority, and output detailed action steps to write the missing controls from scratch.`
    : doc.content;

  try {
    // Generate Gap Score and Checkpoints utilizing the exact response schema rule from gemini-api skill
    const response = await ai.models.generateContent({
      model: "gemini-3.5-flash",
      contents: `
=== TARGET STATUATORY LAWS ===
${regulationsString}

=== COMPANY POLICY DRAFT FOR EVALUATION ===
${evaluationContent}
`,
      config: {
        systemInstruction: `You are a professional legal auditor checking data protection alignment. 
Compare the company policy draft text carefully with the target regulatory clauses.
Identify compliance gaps. Output your assessment strictly as a JSON object matching this schema:
{
  "overall_score": <number representing 0-100% compliance level>,
  "findings": [
    {
      "gap": "<short heading of the compliance omission>",
      "requirement": "<what target legal clause says they must do>",
      "current_state": "<how their current policy text fails or what it says instead>",
      "missing": "<exact wording or control that is missing>",
      "action": "<practical recommendation step to remediate>",
      "priority": "Critical" | "High" | "Medium" | "Low"
    }
  ]
}`,
        responseMimeType: "application/json",
        responseSchema: {
          type: Type.OBJECT,
          required: ["overall_score", "findings"],
          properties: {
            overall_score: { type: Type.INTEGER, description: "Compliance score from 0 to 100" },
            findings: {
              type: Type.ARRAY,
              items: {
                type: Type.OBJECT,
                required: ["gap", "requirement", "current_state", "missing", "action", "priority"],
                properties: {
                  gap: { type: Type.STRING },
                  requirement: { type: Type.STRING },
                  current_state: { type: Type.STRING },
                  missing: { type: Type.STRING },
                  action: { type: Type.STRING },
                  priority: { type: Type.STRING, description: "Must be: Critical, High, Medium, or Low" }
                }
              }
            }
          }
        }
      }
    });

    const parsedData = JSON.parse(response.text || "{}");
    const auditRecord = {
      id: Date.now(),
      documentId: doc.id,
      documentName: doc.filename,
      framework: targetFramework,
      overall_score: parsedData.overall_score || 50,
      report_data: parsedData.findings || [],
      createdAt: new Date().toLocaleDateString()
    };
    audits.push(auditRecord);

    res.json(auditRecord);
  } catch (error: any) {
    console.error("[NodeServerAnalyze] Gemini query failed:", error);
    res.status(500).json({ error: "Analysis failed: " + error.message });
  }
});

app.get("/api/audits", (req, res) => {
  res.json(audits);
});

// 3. Real-world cited chat consultation using Gemini 3.5 API
app.post("/api/chat", async (req, res) => {
  const { message, framework } = req.body;
  if (!message) {
    return res.status(400).json({ error: "Message context is empty." });
  }

  const targetFramework = framework || "ndpa_2023";
  const associatedRegulations = LAWS_DATABASE[targetFramework as keyof typeof LAWS_DATABASE] || LAWS_DATABASE.ndpa_2023;

  // Perform simple keyword search RAG simulation over target legal paragraphs
  const matchedClauses = associatedRegulations.filter(clause => {
    const keywords = message.toLowerCase().split(" ");
    return keywords.some((kw: string) => kw.length > 3 && clause.toLowerCase().includes(kw));
  });

  const finalReferences = matchedClauses.length > 0 ? matchedClauses : associatedRegulations.slice(0, 2);
  const citations = finalReferences.map((ref, i) => ({
    ref_id: `REF-${i + 1}`,
    source: targetFramework === "edo_digital" ? "Edo State Digital Policy" : targetFramework === "ndpa_2023" ? "NDPA 2023" : "NDPR 2019",
    segment: i + 1,
    text_snippet: ref
  }));

  const contextStr = finalReferences.map((ref, i) => `[REF-${i + 1}]\nContent: ${ref}`).join("\n\n");

  try {
    const response = await ai.models.generateContent({
      model: "gemini-3.5-flash",
      contents: `
=== REFERENCE LAWS ===
${contextStr}

=== USER COMPLIANCE QUESTION ===
${message}
`,
      config: {
        systemInstruction: "You are 'Edo Compliance Copilot', an expert legal assistant in Nigerian Data Protection Laws, specialized in the NDPA 2023, NDPR 2019, and the Edo State Digital Policy. Answer user questions precisely based on the reference laws. Use citation tags such as [REF-1] when referring to source components. Keep your tone helpful, technical, objective, and authoritative.",
        temperature: 0.15
      }
    });

    res.json({
      answer: response.text || "I was unable to synthesize a cited answer for this question.",
      citations
    });
  } catch (error: any) {
    console.error("[NodeServerChat] Gemini call failed:", error);
    res.status(500).json({ error: "Chat service error: " + error.message });
  }
});

// ==========================================
// VITE OR STATIC SERVING MIDDLEWARE COUPLING
// ==========================================
async function startServer() {
  if (process.env.NODE_ENV !== "production") {
    console.log("[NodeServer] Integrating Vite live reload middlewares.");
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    console.log("[NodeServer] Serving static bundles from /dist.");
    const distPath = path.join(process.cwd(), "dist");
    app.use(express.static(distPath));
    app.get("*", (req, res) => {
      res.sendFile(path.join(distPath, "index.html"));
    });
  }

  app.listen(PORT, "0.0.0.0", () => {
    console.log(`[NodeServer] Active full-stack portal listening on http://0.0.0.0:${PORT}`);
  });
}

startServer();
