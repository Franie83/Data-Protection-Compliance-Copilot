import React, { useState, useEffect } from "react";
import PaidAssessment from "./components/PaidAssessment";
import { jsPDF } from "jspdf";
import { 
  Shield, CheckCircle, AlertTriangle, MessageSquare, 
  Upload, FileText, Bot, Layers, Info, Trash2, 
  Settings, User, Download, Plus, RefreshCw, ExternalLink, HelpCircle,
  Users, ShieldAlert, Edit, LogOut, LogIn
} from "lucide-react";

interface UserProfile {
  id: number;
  email: string;
  full_name: string;
  organization_name: string;
  role: "super_admin" | "admin" | "user";
  created_at: string;
  is_active: boolean;
}

export default function App() {
  const [activeTab, setActiveTab] = useState<"dashboard" | "documents" | "audit" | "chat" | "flask_info" | "users_management" | "paid_assessment">("dashboard");
  const [documents, setDocuments] = useState<any[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string>("");
  const [selectedFramework, setSelectedFramework] = useState<string>("ndpa_2023");
  const [isUploading, setIsUploading] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isChatting, setIsChatting] = useState(false);
  
  // File upload state bindings
  const [newFileName, setNewFileName] = useState("");
  const [newFileContent, setNewFileContent] = useState("");
  
  // Audits lists and current audit state representation
  const [audits, setAudits] = useState<any[]>([]);
  const [currentAudit, setCurrentAudit] = useState<any | null>(null);
  
  // Chat thread states representation
  const [chatMessages, setChatMessages] = useState<any[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [chatFramework, setChatFramework] = useState("ndpa_2023");

  // User Authentication & Session States
  const [currentUser, setCurrentUser] = useState<UserProfile | null>(null);
  const [allUsers, setAllUsers] = useState<UserProfile[]>([]);
  const [csrfToken, setCsrfToken] = useState("");
  const [demoLoginsEnabled, setDemoLoginsEnabled] = useState(false);
  const [typedPassword, setTypedPassword] = useState("");
  const [authLoading, setAuthLoading] = useState(true);
  const [isSigningIn, setIsSigningIn] = useState(false);
  
  // Admin Regulatory Document Management
  const [regulationsData, setRegulationsData] = useState<any>(null);
  const [selectedRegFramework, setSelectedRegFramework] = useState("ndpa_2023");
  const [regFileContent, setRegFileContent] = useState("");
  const [regFileName, setRegFileName] = useState("");
  const [regVersionLabel, setRegVersionLabel] = useState("");
  const [regSourceFile, setRegSourceFile] = useState<File | null>(null);
  const [selectedChecklistId, setSelectedChecklistId] = useState<number | null>(null);
  const [regChecklistDraft, setRegChecklistDraft] = useState("[]");
  const [isSavingReg, setIsSavingReg] = useState(false);
  const [regFeedback, setRegFeedback] = useState<{ type: "success" | "error"; message: string } | null>(null);
  const [adminDocTabMode, setAdminDocTabMode] = useState<"regulations" | "corporate">("regulations");

  // Login input / state controls
  const [typedEmail, setTypedEmail] = useState("");
  const [loginError, setLoginError] = useState("");
  
  // User administration creation & edit fields
  const [editingUser, setEditingUser] = useState<UserProfile | null>(null);
  const [userFullName, setUserFullName] = useState("");
  const [userEmail, setUserEmail] = useState("");
  const [userOrg, setUserOrg] = useState("");
  const [userPassword, setUserPassword] = useState("");
  const [userRole, setUserRole] = useState<UserProfile["role"]>("user");
  const [userFeedback, setUserFeedback] = useState<{ type: "success" | "error"; message: string } | null>(null);

  const loadWorkspace = async (user: UserProfile | null = currentUser) => {
    await Promise.all([
      fetchDocuments(),
      user?.role !== "user" ? fetchUsers() : Promise.resolve(),
      fetchRegulations(),
    ]);
  };

  const initializeSession = async () => {
    try {
      const response = await fetch("/api/auth/session", { credentials: "include" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Unable to check the sign-in session.");
      setCsrfToken(data.csrf_token || "");
      setDemoLoginsEnabled(Boolean(data.demo_logins_enabled));
      if (data.authenticated && data.user) {
        setCurrentUser(data.user);
        await loadWorkspace(data.user);
      } else {
        setCurrentUser(null);
      }
    } catch (error) {
      console.error("Unable to initialize Flask session:", error);
      setLoginError("The authentication service is unavailable. Please try again.");
      setCurrentUser(null);
    } finally {
      setAuthLoading(false);
    }
  };

  const clearSignedOutWorkspace = (nextCsrfToken = "") => {
    setCsrfToken(nextCsrfToken);
    setCurrentUser(null);
    setTypedEmail("");
    setTypedPassword("");
    setAllUsers([]);
    setDocuments([]);
    setAudits([]);
    setChatMessages([]);
    setCurrentAudit(null);
    setActiveTab("dashboard");
  };

  // A logout response can be interrupted after Flask has already cleared the
  // session. Confirm the authoritative session state before showing an error.
  const confirmServerSignedOut = async () => {
    try {
      const response = await fetch("/api/auth/session", {
        method: "GET",
        credentials: "include",
        cache: "no-store",
      });
      const data = await response.json().catch(() => null);
      if (!response.ok || !data || data.authenticated !== false) return false;
      clearSignedOutWorkspace(data.csrf_token || "");
      return true;
    } catch {
      return false;
    }
  };

  const handleSignOut = async () => {
    setLoginError("");
    try {
      const response = await fetch("/api/auth/logout", {
        method: "POST",
        credentials: "include",
        cache: "no-store",
        headers: { "X-CSRF-Token": csrfToken },
      });
      const data = await response.json().catch(() => ({}));

      // A 401 means the server no longer recognises an authenticated session.
      // Confirm it rather than leaving a stale signed-in screen visible.
      if (response.status === 401) {
        if (await confirmServerSignedOut()) return;
        throw new Error(data.error || "The server could not confirm sign out.");
      }
      if (!response.ok) {
        throw new Error(data.error || `Sign out failed (HTTP ${response.status}).`);
      }

      if (data.authenticated === false) {
        clearSignedOutWorkspace(data.csrf_token || "");
        return;
      }

      // Handle an unexpected/empty success payload by checking Flask directly.
      if (await confirmServerSignedOut()) return;
      throw new Error("The server did not confirm that the session was ended.");
    } catch (error: any) {
      // If the POST response was lost after Flask processed logout, the session
      // endpoint will report anonymous and the UI can safely finish signing out.
      if (await confirmServerSignedOut()) return;
      setLoginError(error.message || "Unable to sign out. Check your connection and retry.");
    }
  };

  const handleSignIn = async () => {
    setLoginError("");
    const targetEmail = typedEmail.trim().toLowerCase();
    if (!targetEmail || !typedPassword) {
      setLoginError("Enter your email address and password.");
      return;
    }
    setIsSigningIn(true);
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken,
        },
        body: JSON.stringify({ email: targetEmail, password: typedPassword }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Invalid email or password.");
      setCsrfToken(data.csrf_token || "");
      setCurrentUser(data.user);
      setTypedEmail("");
      setTypedPassword("");
      await loadWorkspace(data.user);
    } catch (error: any) {
      setLoginError(error.message || "Authentication failed. Please try again.");
    } finally {
      setIsSigningIn(false);
    }
  };

  const handleDemoSignIn = async (role: "super_admin" | "admin" | "user") => {
    setLoginError("");
    setIsSigningIn(true);
    try {
      const response = await fetch("/api/auth/demo-login", {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken,
        },
        body: JSON.stringify({ role }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Development quick access failed.");
      setCsrfToken(data.csrf_token || "");
      setCurrentUser(data.user);
      setTypedEmail("");
      setTypedPassword("");
      await loadWorkspace(data.user);
    } catch (error: any) {
      setLoginError(error.message || "Development quick access failed.");
    } finally {
      setIsSigningIn(false);
    }
  };

  // Restore identity only from the server-side Flask session.
  useEffect(() => {
    initializeSession();
  }, []);

  const fetchRegulations = async () => {
    try {
      const res = await fetch("/api/regulations", { credentials: "include" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Unable to load regulatory versions.");
      setRegulationsData(data);
    } catch (e) {
      console.error("Failed to load regulatory versions from Flask:", e);
    }
  };

  // Synchronize input fields of official laws whenever active selection changes
  useEffect(() => {
    if (regulationsData) {
      const meta = regulationsData.metadata[selectedRegFramework];
      setRegFileName(meta?.filename || "");
      const clauses = regulationsData.database[selectedRegFramework] || [];
      setRegFileContent(clauses.join("\n\n"));
    }
  }, [selectedRegFramework, regulationsData]);

  const fetchUsers = async () => {
    try {
      const res = await fetch("/api/admin/users", { credentials: "include" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Unable to load administrator accounts.");
      setAllUsers(data.users || []);
    } catch (e) {
      console.error("Failed to load Flask administrator account list:", e);
      setAllUsers([]);
    }
  };

  const fetchDocuments = async () => {
    try {
      const res = await fetch("/api/documents");
      const data = await res.json();
      setDocuments(data);
      if (data.length > 0 && !selectedDocId) {
        setSelectedDocId(data[0].id.toString());
      }
    } catch (e) {
      console.error("Failed to load documents:", e);
    }
  };

  // User Administration: all account mutations are handled by Flask.
  const handleSaveUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setUserFeedback(null);
    if (!userFullName.trim() || !userEmail.trim()) {
      setUserFeedback({ type: "error", message: "Full Name and Email address are required." });
      return;
    }
    if (!editingUser && userPassword.length < 12) {
      setUserFeedback({ type: "error", message: "The initial password must contain at least 12 characters." });
      return;
    }

    try {
      const endpoint = editingUser
        ? `/api/admin/users/${editingUser.id}`
        : "/api/admin/users";
      const res = await fetch(endpoint, {
        method: editingUser ? "PUT" : "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken,
        },
        body: JSON.stringify({
          full_name: userFullName,
          email: userEmail,
          organization_name: userOrg,
          role: userRole,
          ...(!editingUser ? { password: userPassword } : {}),
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "The account operation failed.");

      setUserFeedback({
        type: "success",
        message: editingUser
          ? "Flask account profile updated successfully."
          : "Flask account created. Share the initial password securely outside this application.",
      });
      clearUserForm();
      await fetchUsers();
    } catch (err: any) {
      setUserFeedback({ type: "error", message: err.message || "An unexpected account error occurred." });
    }
  };

  const handleEditUserClick = (user: UserProfile) => {
    setEditingUser(user);
    setUserFullName(user.full_name);
    setUserEmail(user.email);
    setUserOrg(user.organization_name || "");
    setUserRole(user.role);
    setUserPassword("");
    setUserFeedback(null);
  };

  const handleDeleteUser = async (userId: number) => {
    if (userId === currentUser?.id) {
      setUserFeedback({ type: "error", message: "You cannot deactivate your own administrator account." });
      return;
    }

    try {
      const res = await fetch(`/api/admin/users/${userId}/deactivate`, {
        method: "POST",
        credentials: "include",
        headers: { "X-CSRF-Token": csrfToken },
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Unable to deactivate this account.");
      setUserFeedback({ type: "success", message: "Account deactivated. Its records and audit history have been retained." });
      if (editingUser?.id === userId) clearUserForm();
      await fetchUsers();
    } catch (err: any) {
      setUserFeedback({ type: "error", message: err.message || "Unable to deactivate account." });
    }
  };

  const handleReactivateUser = async (userId: number) => {
    try {
      const res = await fetch(`/api/admin/users/${userId}/reactivate`, {
        method: "POST",
        credentials: "include",
        headers: { "X-CSRF-Token": csrfToken },
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Unable to reactivate this account.");
      setUserFeedback({ type: "success", message: "Account reactivated successfully." });
      await fetchUsers();
    } catch (err: any) {
      setUserFeedback({ type: "error", message: err.message || "Unable to reactivate account." });
    }
  };

  const clearUserForm = () => {
    setEditingUser(null);
    setUserFullName("");
    setUserEmail("");
    setUserOrg("");
    setUserPassword("");
    setUserRole("user");
  };

  const deleteDocument = async (id: number) => {
    try {
      const response = await fetch(`/api/documents/${id}`, {
        method: "DELETE",
        headers: { "X-CSRF-Token": csrfToken },
        credentials: "include"
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.error || "Unable to archive document.");
      }
      await fetchDocuments();
    } catch (e) {
      console.error(e);
    }
  };

  // Handles manual policy creation
  const handleUploadPolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newFileName.trim()) return;
    setIsUploading(true);

    try {
      const res = await fetch("/api/documents", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken
        },
        credentials: "include",
        body: JSON.stringify({
          filename: newFileName.endsWith(".docx") || newFileName.endsWith(".pdf") ? newFileName : `${newFileName}.docx`,
          content: newFileContent // blank policy documents are intentionally accepted
        })
      });
      if (res.ok) {
        setNewFileName("");
        setNewFileContent("");
        await fetchDocuments();
        setActiveTab("documents");
      }
    } catch (e) {
      console.error(e);
    } finally {
      setIsUploading(false);
    }
  };

  // Upload a new regulatory source version. Uploading never activates it.
  const handleSaveRegulation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!regVersionLabel.trim()) {
      setRegFeedback({ type: "error", message: "Enter a unique source version label before uploading." });
      return;
    }
    if (!regSourceFile && !regFileContent.trim()) {
      setRegFeedback({ type: "error", message: "Choose a source file or provide extracted source text." });
      return;
    }
    setIsSavingReg(true);
    setRegFeedback(null);
    try {
      const headers: Record<string, string> = { "X-CSRF-Token": csrfToken };
      let body: BodyInit;
      if (regSourceFile) {
        const form = new FormData();
        form.append("file", regSourceFile);
        form.append("instrument_key", selectedRegFramework);
        form.append("version_label", regVersionLabel.trim());
        body = form;
      } else {
        headers["Content-Type"] = "application/json";
        body = JSON.stringify({
          instrument_key: selectedRegFramework,
          version_label: regVersionLabel.trim(),
          filename: regFileName.trim() || (selectedRegFramework + "-" + regVersionLabel.trim() + ".pdf"),
          content: regFileContent,
        });
      }
      const res = await fetch("/api/admin/regulations", {
        method: "POST", credentials: "include", headers, body,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Regulatory source upload failed.");
      const sourceId = data.source.id;
      const compared = await fetch("/api/admin/regulations/" + sourceId + "/compare", {
        method: "POST", credentials: "include",
        headers: { "X-CSRF-Token": csrfToken },
      });
      const compareData = await compared.json();
      if (!compared.ok) throw new Error("Source was saved but comparison failed: " + (compareData.error || "Unknown error"));
      setRegFeedback({
        type: "success",
        message: "Version " + regVersionLabel.trim() + " was saved pending review. A text comparison proposal was created; this version is not active until its source and revised checklist are separately approved and activated.",
      });
      setRegVersionLabel("");
      setRegSourceFile(null);
      await fetchRegulations();
    } catch (err: any) {
      setRegFeedback({ type: "error", message: err.message || "The regulatory source operation failed." });
    } finally {
      setIsSavingReg(false);
    }
  };

  const reviseRegulatoryChecklist = async () => {
    if (!selectedChecklistId) return;
    try {
      const items = JSON.parse(regChecklistDraft);
      const response = await fetch("/api/admin/regulations/checklists/" + selectedChecklistId + "/revise", {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        body: JSON.stringify({ items }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Checklist revision failed.");
      setRegFeedback({ type: "success", message: "Checklist criteria saved. Review the legal references, then approve the checklist separately." });
      await fetchRegulations();
    } catch (err: any) {
      setRegFeedback({ type: "error", message: err instanceof SyntaxError ? "Checklist editor must contain valid JSON." : (err.message || "Checklist revision failed.") });
    }
  };

  const reviewRegulatorySource = async (sourceId: number) => {
    try {
      const response = await fetch("/api/admin/regulations/" + sourceId + "/review", {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        body: JSON.stringify({ decision: "approve", notes: "Reviewed by an authorised administrator." }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Source approval failed.");
      setRegFeedback({ type: "success", message: "Source approved. Checklist approval and activation are still required." });
      await fetchRegulations();
    } catch (err: any) {
      setRegFeedback({ type: "error", message: err.message || "Source approval failed." });
    }
  };

  const reviewRegulatoryChecklist = async (checklistId: number) => {
    try {
      const response = await fetch("/api/admin/regulations/checklists/" + checklistId + "/review", {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        body: JSON.stringify({ decision: "approve", notes: "Checklist criteria and source references reviewed by an authorised administrator." }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Checklist approval failed.");
      setRegFeedback({ type: "success", message: "Checklist approved. The source and checklist can now be activated together." });
      await fetchRegulations();
    } catch (err: any) {
      setRegFeedback({ type: "error", message: err.message || "Checklist approval failed." });
    }
  };

  const activateRegulatorySource = async (sourceId: number) => {
    try {
      const response = await fetch("/api/admin/regulations/" + sourceId + "/activate", {
        method: "POST", credentials: "include",
        headers: { "X-CSRF-Token": csrfToken },
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Activation failed.");
      setRegFeedback({ type: "success", message: "Approved source and checklist activated for new assessments. Earlier versions remain retained." });
      await fetchRegulations();
    } catch (err: any) {
      setRegFeedback({ type: "error", message: err.message || "Activation failed." });
    }
  };

  // Helper to wrap text cleanly in jsPDF
  const addWrappedText = (doc: any, text: string, x: number, y: number, maxWidth: number, lineHeight: number = 5): number => {
    const lines = doc.splitTextToSize(text, maxWidth);
    lines.forEach((line: string) => {
      doc.text(line, x, y);
      y += lineHeight;
    });
    return y;
  };

  // Programmatic high-fidelity PDF download compiler
  const downloadAuditAsPDF = () => {
    if (!currentAudit) return;
    
    // Create new A4 layout document in portrait mode
    const doc = new jsPDF("p", "mm", "a4");
    
    const pageWidth = 210;
    const pageHeight = 297;
    const margin = 20;
    const contentWidth = pageWidth - (margin * 2);
    
    // ---------------------------------------------------------
    // PAGE 1: PRESTIGE REGULATORY AUDIT & PERFORMANCE CERTIFICATE
    // ---------------------------------------------------------
    
    // Draw robust background frame
    doc.setDrawColor(15, 23, 42); // slate-900 / Deep charcoal
    doc.setLineWidth(1.2);
    doc.rect(10, 10, pageWidth - 20, pageHeight - 20); // outer border
    
    doc.setDrawColor(148, 163, 184); // slate-400 / Light accent border
    doc.setLineWidth(0.4);
    doc.rect(12, 12, pageWidth - 24, pageHeight - 24); // inner border

    // Header Agency Signposts
    doc.setFont("helvetica", "bold");
    doc.setFontSize(10);
    doc.setTextColor(71, 85, 105); // slate-600
    doc.text("EDO STATE DIGITAL INNOVATION AGENCY (ESDIA)", pageWidth / 2, 22, { align: "center" });
    
    doc.setFontSize(7.5);
    doc.setTextColor(148, 163, 184); // slate-400
    doc.text("SUB-NATIONAL DATA REGULATORY PANEL • COMPLIANCE COPILOT SECURE NETWORK", pageWidth / 2, 27, { align: "center" });

    // Official Decorative Gold Badge Seal
    doc.setDrawColor(16, 185, 129); // emerald-500
    doc.setFillColor(240, 253, 250); // emerald-50
    doc.setLineWidth(0.8);
    doc.circle(pageWidth / 2, 48, 12, "FD");
    
    doc.setFont("helvetica", "bold");
    doc.setFontSize(14);
    doc.setTextColor(5, 150, 105); // emerald-600
    doc.text("★", pageWidth / 2, 52, { align: "center" });

    // Certificate Title block
    doc.setFont("helvetica", "bold");
    doc.setFontSize(15);
    doc.setTextColor(15, 23, 42); // slate-900
    doc.text("CERTIFICATE OF COMPLIANCE GAP PERFORMANCE", pageWidth / 2, 70, { align: "center" });
    
    doc.setFont("helvetica", "italic");
    doc.setFontSize(9);
    doc.setTextColor(100, 116, 139); // slate-500
    doc.text("Officially registering compliance grades after dynamic RAG cross-examination against state directives", pageWidth / 2, 76, { align: "center" });

    // Evaluated Organization & File Details panel (Slate container)
    doc.setFillColor(248, 250, 252); // slate-50
    doc.rect(20, 83, pageWidth - 40, 48, "F");
    doc.setDrawColor(226, 232, 240); // slate-200
    doc.setLineWidth(0.5);
    doc.rect(20, 83, pageWidth - 40, 48, "D");

    doc.setFont("helvetica", "bold");
    doc.setFontSize(7.5);
    doc.setTextColor(148, 163, 184); // slate-400
    doc.text("EVALUATED DATA CONTROLLER ENTITY:", pageWidth / 2, 91, { align: "center" });
    
    doc.setFont("helvetica", "bold");
    doc.setFontSize(12);
    doc.setTextColor(15, 23, 42); // slate-900
    const entityOrg = currentUser?.organization_name || "Seeded Compliance Sandbox Org";
    doc.text(entityOrg.toUpperCase(), pageWidth / 2, 98, { align: "center" });

    doc.setFont("helvetica", "bold");
    doc.setFontSize(7.5);
    doc.setTextColor(148, 163, 184); // slate-400
    doc.text("EVIDENCE POLICY MANUAL FILE REFERENCE:", pageWidth / 2, 107, { align: "center" });
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9.5);
    doc.setTextColor(79, 70, 229); // indigo-600
    doc.text(currentAudit.documentName, pageWidth / 2, 113, { align: "center" });

    doc.setFont("helvetica", "normal");
    doc.setFontSize(8);
    doc.setTextColor(148, 163, 184);
    doc.text(`Verification Stamp: ${currentAudit.id}`, pageWidth / 2, 122, { align: "center" });

    // Grade and alignment tier container box
    const scoreVal = currentAudit.overall_score;
    let badgeText = "";
    if (scoreVal >= 85) {
      badgeText = "EXCELLENT STATUS ALIGNMENT";
      doc.setFillColor(236, 253, 245); // emerald-50 bg
      doc.setDrawColor(16, 185, 129);  // emerald-500 border
    } else if (scoreVal >= 50) {
      badgeText = "SATISFACTORY ALIGNMENT TIER";
      doc.setFillColor(254, 243, 199); // amber-50 bg
      doc.setDrawColor(245, 158, 11);  // amber-500 border
    } else {
      badgeText = "CRITICAL GAP REMEDIATION REQUIRED";
      doc.setFillColor(254, 226, 226); // rose-50 bg
      doc.setDrawColor(239, 68, 68);    // rose-500 border
    }
    
    doc.setLineWidth(0.8);
    doc.rect(35, 140, pageWidth - 70, 42, "FD");
    
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9.5);
    doc.setTextColor(100, 116, 139); // slate-500
    doc.text("AGGREGATED PERFORMANCE INTEGRITY VALUE", pageWidth / 2, 148, { align: "center" });
    
    doc.setFont("helvetica", "bold");
    doc.setFontSize(28);
    doc.setTextColor(15, 23, 42); // slate-900
    doc.text(`${scoreVal}%`, pageWidth / 2, 162, { align: "center" });
    
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9);
    doc.setTextColor(30, 41, 59); // slate-800
    doc.text(badgeText, pageWidth / 2, 174, { align: "center" });

    // Framework detail metadata
    doc.setFont("helvetica", "bold");
    doc.setFontSize(8.5);
    doc.setTextColor(15, 23, 42); // slate-900
    doc.text("TARGET COMPLIANCE REGULATION SCHEME:", margin, 197);
    
    const targetFrameworkName = currentAudit.framework === "edo_digital" ? "Edo State Digital Policy" : currentAudit.framework === "ndpa_2023" ? "Nigeria Data Protection Act (NDPA) 2023" : "Nigeria Data Protection Regulation (NDPR) 2019";
    doc.setFont("helvetica", "normal");
    doc.setFontSize(9.5);
    doc.text(targetFrameworkName, margin, 202);

    // Dynamic priority roadmap bullets summaries on certificate base
    doc.setFont("helvetica", "bold");
    doc.setFontSize(8.5);
    doc.setTextColor(15, 23, 42);
    doc.text("URGENT REMEDIATION MILESTONES DEFINED:", margin, 212);
    
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8);
    doc.setTextColor(100, 116, 139);
    
    let yBadgePos = 218;
    if (currentAudit.report_data && currentAudit.report_data.length > 0) {
      const topPriorityItems = currentAudit.report_data.slice(0, 3);
      topPriorityItems.forEach((item: any) => {
        const lineStr = `• [${item.priority}] ${item.gap}: ${item.action}`;
        const wrappedLines = doc.splitTextToSize(lineStr, contentWidth);
        wrappedLines.forEach((splitLine: string) => {
          if (yBadgePos < 252) {
            doc.text(splitLine, margin, yBadgePos);
            yBadgePos += 4.5;
          }
        });
      });
    } else {
      doc.text("✓ Absolute compliance met! No statutory gap points or remediation milestones exist.", margin, yBadgePos);
    }

    // Footnotes signature separator line
    doc.setDrawColor(226, 232, 240);
    doc.line(20, 258, pageWidth - 20, 258);

    doc.setFont("helvetica", "bold");
    doc.setFontSize(7);
    doc.setTextColor(148, 163, 184); // slate-400
    doc.text("OFFICER IN CHARGE: ESDIA AUTOMATED AUDIT COPILOT", margin, 265);
    doc.text(`ISSUED ON CHRONOS STAMP: ${currentAudit.createdAt}`, margin, 270);
    doc.setFontSize(8);
    doc.setTextColor(15, 23, 42);
    doc.text("EDO STATE GOVERNMENT • NIGERIA", pageWidth - margin, 265, { align: "right" });
    doc.setFontSize(6.5);
    doc.setTextColor(148, 163, 184);
    doc.text("Authorized by the Edo Digital Innovation Agency under active data directives.", pageWidth - margin, 270, { align: "right" });

    // ---------------------------------------------------------
    // PAGE 2+: DETAILED GAP FINDINGS REGISTER REPORT LEDGER
    // ---------------------------------------------------------
    if (currentAudit.report_data && currentAudit.report_data.length > 0) {
      doc.addPage();
      
      let pageIndex = 2;
      let currY = 25;
      
      const drawLedgerFooter = (pNum: number) => {
        doc.setDrawColor(226, 232, 240);
        doc.setLineWidth(0.4);
        doc.line(15, 280, pageWidth - 15, 280);
        
        doc.setFont("helvetica", "normal");
        doc.setFontSize(8);
        doc.setTextColor(148, 163, 184);
        doc.text(`Edo Compliance Copilot • Audit Registry Ledger ID: ${currentAudit.id}`, 15, 286);
        doc.text(`Page ${pNum}`, pageWidth - 15, 286, { align: "right" });
      };

      // Secondary header titles
      doc.setFont("helvetica", "bold");
      doc.setFontSize(13);
      doc.setTextColor(15, 23, 42); // slate-900
      doc.text("REGULATORY COMPLIANCE GAP ANALYSIS REGISTRY AND REMEDIATION LEDGER", 15, 15);
      
      doc.setFont("helvetica", "normal");
      doc.setFontSize(8);
      doc.setTextColor(100, 116, 139);
      doc.text("Comprehensive ledger reporting dynamic omissions detected with high-resolution action instructions to reach absolute alignment.", 15, 20);

      drawLedgerFooter(pageIndex);

      currentAudit.report_data.forEach((gapItem: any, itemIdx: number) => {
        // Safe check for vertical space. We need about 60 units to render cleanly.
        if (currY + 58 > 275) {
          doc.addPage();
          pageIndex++;
          currY = 25;
          drawLedgerFooter(pageIndex);
        }

        // Checkpoint box bar with colored tags
        const urgent = gapItem.priority === "Critical" || gapItem.priority === "High";
        if (urgent) {
          doc.setFillColor(254, 242, 242); // slate red bg
          doc.setDrawColor(239, 68, 68);    // border red
        } else {
          doc.setFillColor(255, 251, 235); // amber yellow bg
          doc.setDrawColor(245, 158, 11);  // border amber
        }
        
        doc.rect(15, currY, pageWidth - 30, 8, "F");
        doc.setLineWidth(0.8);
        doc.line(15, currY, 15, currY + 8); // badge color bar

        // Text titles on the bar
        doc.setFont("helvetica", "bold");
        doc.setFontSize(8.5);
        doc.setTextColor(15, 23, 42);
        doc.text(`Checkpoint #${itemIdx + 1}: ${gapItem.gap}`, 18, currY + 5.5);
        
        doc.setFontSize(7.5);
        const classificationStr = `${gapItem.priority.toUpperCase()} RISK DESIGNATION`;
        doc.text(classificationStr, pageWidth - 18, currY + 5.5, { align: "right" });

        currY += 13;

        // Content items: STATUTORY RULE
        doc.setFont("helvetica", "bold");
        doc.setFontSize(7.5);
        doc.setTextColor(100, 116, 139); // slate-500
        doc.text("1. GOVERNING LAW MANDATE REF:", 18, currY);
        currY += 3.5;
        
        doc.setFont("helvetica", "normal");
        doc.setFontSize(8);
        doc.setTextColor(51, 65, 85); // slate-700
        currY = addWrappedText(doc, gapItem.clause, 18, currY, pageWidth - 36, 4) + 2.5;

        // Content items: OMISSIONS
        doc.setFont("helvetica", "bold");
        doc.setFontSize(7.5);
        doc.setTextColor(100, 116, 139);
        doc.text("2. IDENTIFIED ORGANIZATIONAL GAPS / DISCOVERY:", 18, currY);
        currY += 3.5;
        
        doc.setFont("helvetica", "normal");
        doc.setFontSize(8);
        doc.setTextColor(220, 38, 38); // Red text highlights omission gaps
        currY = addWrappedText(doc, gapItem.discovered || "Requirement totally missing from provided policy manual files.", 18, currY, pageWidth - 36, 4) + 2.5;

        // Content items: PRESCRIBED ACTION
        doc.setFont("helvetica", "bold");
        doc.setFontSize(7.5);
        doc.setTextColor(100, 116, 139);
        doc.text("3. CORRECTIVE REMEDIATION MILESTONE:", 18, currY);
        currY += 3.5;
        
        doc.setFont("helvetica", "bold");
        doc.setFontSize(8);
        doc.setTextColor(5, 150, 105); // emerald-600 highlights action plan
        currY = addWrappedText(doc, gapItem.action, 18, currY, pageWidth - 36, 4) + 7; // gap spacing before next checkpoint
      });
    }

    // Save and invoke clean local PDF download
    doc.save(`Edo_Compliance_Audit_Certificate_${currentAudit.id}.pdf`);
  };

  // Triggers Gemini AI-powered compliance gap logic
  const handleRunAudit = async () => {
    if (!selectedDocId) return;
    setIsAnalyzing(true);
    setCurrentAudit(null);

    try {
      const res = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          documentId: selectedDocId,
          framework: selectedFramework
        })
      });
      const data = await res.json();
      setCurrentAudit(data);
      setAudits([data, ...audits]);
    } catch (e) {
      console.error(e);
    } finally {
      setIsAnalyzing(false);
    }
  };

  // Triggers cited consultation message sends
  const handleSendQuery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatInput.trim()) return;

    const userMsg = {
      id: Date.now(),
      sender: "user",
      text: chatInput,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    setChatMessages(prev => [...prev, userMsg]);
    const currentInput = chatInput;
    setChatInput("");
    setIsChatting(true);

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: currentInput,
          framework: chatFramework
        })
      });
      const data = await res.json();
      
      const assistantMsg = {
        id: Date.now() + 1,
        sender: "assistant",
        text: data.answer,
        citations: data.citations,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      };
      setChatMessages(prev => [...prev, assistantMsg]);
    } catch (e) {
      console.error(e);
    } finally {
      setIsChatting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col text-slate-800">
      
      {/* Dynamic Visual Header block */}
      <header className="bg-slate-900 border-b border-slate-800 text-white py-5 px-6 sticky top-0 z-50 shadow-sm">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="flex items-center space-x-3">
            <div className="h-10 w-10 bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 rounded-xl flex items-center justify-center font-bold">
              ⚖️
            </div>
            <div>
              <h1 className="text-xl font-extrabold tracking-tight flex items-center space-x-2">
                <span className="bg-gradient-to-r from-emerald-400 to-teal-300 bg-clip-text text-transparent">Edo Compliance Copilot</span>
                <span className="bg-emerald-500/10 text-emerald-400 text-[10px] uppercase font-mono px-2 py-0.5 rounded border border-emerald-500/30">Live Sandbox</span>
              </h1>
              <p className="text-xs text-slate-400 mt-0.5">Dual Mode Preview: Real-Time Gemini AI Sandbox & Code Directory Viewer</p>
            </div>
          </div>

          <div className="flex items-center space-x-4">
            <span className="text-xs text-slate-400 bg-slate-800 px-3 py-1.5 rounded-lg border border-slate-700/60 font-mono">
              🟢 Status: Active (Gemini RAG Engines Linked)
            </span>
          </div>
        </div>
      </header>

      {/* Quick Switch Test Identity Bar */}
      <div className="bg-slate-150 border-b border-slate-200 py-3 px-6 shadow-xs">
        <div className="max-w-7xl mx-auto flex flex-col md:flex-row items-center justify-between gap-3 text-xs">
          <div className="flex items-center space-x-2">
            <span className="font-mono text-[9px] uppercase font-bold text-slate-500 bg-slate-200/95 px-2.5 py-1 rounded border border-slate-300">Active Session</span>
            {currentUser ? (
              <span className="text-slate-800 font-semibold flex flex-wrap items-center gap-1.5">
                <User className="h-3.5 w-3.5 text-indigo-600 inline" />
                <span><strong>{currentUser.full_name}</strong></span>
                <span className="text-slate-400 font-mono">({currentUser.email})</span>
                <span className={`px-2 py-0.2 rounded text-[9px] font-extrabold font-mono border uppercase tracking-wider ${currentUser.role === "super_admin" ? "bg-emerald-100 text-emerald-800 border-emerald-200" : currentUser.role === "admin" ? "bg-purple-100 text-purple-800 border-purple-200" : "bg-sky-100 text-sky-800 border-sky-200"}`}>
                  {currentUser.role === "super_admin" ? "Super Admin" : currentUser.role}
                </span>
                {currentUser.organization_name && <span className="text-slate-400 font-normal">| {currentUser.organization_name}</span>}
              </span>
            ) : (
              <span className="text-slate-500 font-medium font-mono">Signed Out (Please authenticate below)</span>
            )}
          </div>
          
          <div className="flex items-center space-x-2">
            {currentUser && (
              <button
                onClick={handleSignOut}
                className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-[11px] font-bold text-rose-700 bg-rose-50 hover:bg-rose-100 border border-rose-200 transition cursor-pointer"
                title="Sign out of your authenticated account"
              >
                <LogOut className="h-3 w-3" />
                <span>Sign Out</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {authLoading ? (
        <div className="flex-grow flex items-center justify-center px-4 py-16">
          <p className="text-sm text-slate-500">Checking secure sign-in session…</p>
        </div>
      ) : !currentUser ? (
        <div className="flex-grow max-w-md w-full mx-auto px-4 py-16 flex flex-col justify-center animate-fade-in" id="login_portal_block">
          <div className="bg-white border border-slate-200 rounded-3xl p-8 shadow-xl space-y-6">
            <div className="text-center space-y-1.5">
              <div className="h-12 w-12 bg-emerald-500/10 border border-emerald-500/20 text-emerald-600 rounded-2xl flex items-center justify-center font-bold text-xl mx-auto mb-3">
                ⚖️
              </div>
              <h2 className="text-2xl font-extrabold text-slate-900 tracking-tight">Sign In to Copilot</h2>
              <p className="text-xs text-slate-500 max-w-sm mx-auto">
                Sign in with the email address and password assigned to your DPCC account.
              </p>
            </div>

            {loginError && (
              <div className="p-3 bg-rose-50 text-rose-800 border border-rose-200 text-xs rounded-lg leading-relaxed">
                ⚠️ {loginError}
              </div>
            )}

            <form onSubmit={(e) => { e.preventDefault(); handleSignIn(); }} className="space-y-4">
              <div>
                <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider font-mono mb-1">Corporate Email Address</label>
                <div className="relative">
                  <span className="absolute inset-y-0 left-0 pl-3 flex items-center text-slate-400">
                    <User className="h-4 w-4 text-slate-400" />
                  </span>
                  <input 
                    type="email" 
                    required 
                    placeholder="e.g. admin@edocompliance.gov.ng"
                    value={typedEmail}
                    onChange={(e) => setTypedEmail(e.target.value)}
                    className="w-full text-xs pl-9 pr-3 py-3 rounded-xl border border-slate-300 focus:border-slate-900 focus:outline-none bg-white transition"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider font-mono mb-1">Password Credentials</label>
                <input
                  type="password"
                  required
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  value={typedPassword}
                  onChange={(e) => setTypedPassword(e.target.value)}
                  className="w-full text-xs px-3 py-3 rounded-xl border border-slate-300 focus:border-slate-900 focus:outline-none bg-white transition"
                />
              </div>

              <button 
                type="submit" 
                disabled={isSigningIn || !csrfToken}
                className="w-full bg-slate-900 hover:bg-slate-800 disabled:opacity-60 disabled:cursor-not-allowed text-white text-xs font-bold py-3 px-4 rounded-xl transition shadow-md hover:shadow-slate-900/10 cursor-pointer flex items-center justify-center space-x-1.5"
              >
                <LogIn className="h-4 w-4" />
                <span>{isSigningIn ? "Signing In…" : "Sign In Securely"}</span>
              </button>
            </form>

            {demoLoginsEnabled && (
              <div className="border-t border-dashed border-amber-200 pt-5 space-y-3">
                <div className="text-center">
                  <p className="text-[10px] font-extrabold uppercase tracking-wider text-amber-800">Development Quick Access</p>
                  <p className="text-[10px] text-slate-500 mt-1">Local testing accounts only. Disabled outside local development.</p>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <button
                    type="button"
                    onClick={() => handleDemoSignIn("super_admin")}
                    disabled={isSigningIn || !csrfToken}
                    className="rounded-xl border border-emerald-200 bg-emerald-50 hover:bg-emerald-100 disabled:opacity-50 px-3 py-3 text-[11px] font-bold text-emerald-900 transition"
                  >
                    {isSigningIn ? "Please wait…" : "Quick Access: Super Admin"}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDemoSignIn("admin")}
                    disabled={isSigningIn || !csrfToken}
                    className="rounded-xl border border-purple-200 bg-purple-50 hover:bg-purple-100 disabled:opacity-50 px-3 py-3 text-[11px] font-bold text-purple-900 transition"
                  >
                    {isSigningIn ? "Please wait…" : "Quick Access: Admin"}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDemoSignIn("user")}
                    disabled={isSigningIn || !csrfToken}
                    className="rounded-xl border border-sky-200 bg-sky-50 hover:bg-sky-100 disabled:opacity-50 px-3 py-3 text-[11px] font-bold text-sky-900 transition"
                  >
                    {isSigningIn ? "Please wait…" : "Quick Access: User"}
                  </button>
                </div>
              </div>
            )}

          </div>
        </div>
      ) : (
        /* Primary Container Box split-grid */
        <div className="flex-grow max-w-7xl w-full mx-auto px-4 sm:px-6 py-8 grid grid-cols-1 lg:grid-cols-4 gap-8">
        
        {/* Navigation Sidebar */}
        <aside className="lg:col-span-1 space-y-6">
          <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm space-y-1">
            <p className="text-[10px] font-extrabold text-slate-400 px-3 mb-2 uppercase tracking-widest font-mono">Operations Room</p>
            
            <button 
              onClick={() => setActiveTab("dashboard")}
              className={`w-full flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition cursor-pointer ${activeTab === "dashboard" ? "bg-slate-900 text-white" : "hover:bg-slate-100 text-slate-600"}`}
            >
              <Layers className="h-4 w-4" />
              <span>Overview & Policies</span>
            </button>

            <button 
              onClick={() => setActiveTab("documents")}
              className={`w-full flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition cursor-pointer ${activeTab === "documents" ? "bg-slate-900 text-white" : "hover:bg-slate-100 text-slate-600"}`}
            >
              <Upload className="h-4 w-4" />
              <span>File Management</span>
            </button>

            <button
              onClick={() => setActiveTab("paid_assessment")}
              className={`w-full flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition cursor-pointer ${activeTab === "paid_assessment" ? "bg-emerald-700 text-white" : "hover:bg-slate-100 text-slate-600"}`}
            >
              <Shield className="h-4 w-4" />
              <span>Paid Compliance Assessment</span>
            </button>

            <button 
              onClick={() => setActiveTab("audit")}
              className={`w-full flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition cursor-pointer ${activeTab === "audit" ? "bg-slate-900 text-white" : "hover:bg-slate-100 text-slate-600"}`}
            >
              <Shield className="h-4 w-4" />
              <span>AI Comparative Audit</span>
            </button>

            <button 
              onClick={() => setActiveTab("chat")}
              className={`w-full flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition cursor-pointer ${activeTab === "chat" ? "bg-slate-900 text-white" : "hover:bg-slate-100 text-slate-600"}`}
            >
              <MessageSquare className="h-4 w-4" />
              <span>RAG Chat Consultant</span>
            </button>

            <div className="border-t border-slate-100 my-4 pt-4"></div>

            <button 
              onClick={() => setActiveTab("flask_info")}
              className={`w-full flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition cursor-pointer ${activeTab === "flask_info" ? "bg-emerald-50 text-emerald-800 border border-emerald-100" : "hover:bg-slate-100 text-slate-600"}`}
            >
              <FileText className="h-4 w-4 text-emerald-600" />
              <span>Python Code Desk</span>
            </button>

            {currentUser?.role !== "user" && (
              <button 
                onClick={() => setActiveTab("users_management")}
                className={`w-full flex items-center space-x-3 px-3.5 py-2.5 rounded-lg text-xs font-semibold transition cursor-pointer ${activeTab === "users_management" ? "bg-purple-900 border-purple-800 text-white" : "bg-purple-50 hover:bg-purple-100 text-purple-900 border border-purple-100/50 mt-1"}`}
              >
                <Users className="h-4 w-4 text-purple-600" />
                <span className="flex items-center justify-between w-full">
                  <span>{currentUser.role === "super_admin" ? "Manage All Accounts" : "Manage User Accounts"}</span>
                  <span className="bg-purple-200/60 text-purple-900 text-[8px] px-1.5 py-0.5 rounded uppercase font-bold font-mono">Control</span>
                </span>
              </button>
            )}
          </div>

          {/* Quick legal notice widget banner */}
          <div className="bg-indigo-900 text-indigo-100 rounded-2xl p-5 border border-indigo-800 shadow-sm space-y-3.5">
            <div className="flex items-center space-x-2">
              <Shield className="h-4 w-4 text-emerald-400" />
              <h4 className="text-xs font-bold font-mono tracking-wider">REGULATORY CODES</h4>
            </div>
            <p className="text-[11px] leading-relaxed text-indigo-200">
              This system assesses files against official Edo subnational guides, the Nigeria Data Protection Act (NDPA) 2023, and NDPR 2019 legal requirements.
            </p>
          </div>
        </aside>

        {/* Dynamic Content Window pane */}
        <main className="lg:col-span-3 min-h-[500px]">
          
          {/* TAB 1: DASHBOARD VIEW */}
          {activeTab === "dashboard" && (
            <div className="space-y-8 animate-fade-in">
              <div className="bg-gradient-to-br from-slate-900 to-indigo-950 text-white rounded-3xl p-8 border border-slate-800 shadow-lg relative overflow-hidden">
                <div className="absolute inset-0 bg-[radial-gradient(circle_at_80%_20%,rgba(16,185,129,0.06),transparent_50%)]"></div>
                <div className="relative z-10 max-w-2xl">
                  <span className="inline-block text-[10px] uppercase font-bold font-mono bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 px-2.5 py-1 rounded mb-4">Official Nigerian Regulations</span>
                  <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight lead-snug">Empower Your Compliance Officers with Smart AI Auditing</h2>
                  <p className="text-xs text-slate-300 mt-3 leading-relaxed">
                    Test your corporate policies directly in this sandbox powered by live Gemini 3.5 models! Ingest any data protection policy text, select a standard regulatory framework, and receive full gap identification lists instantly.
                  </p>
                  <div className="mt-6 flex flex-wrap gap-3">
                    <button onClick={() => setActiveTab("audit")} className="bg-emerald-500 hover:bg-emerald-400 text-slate-900 text-xs font-bold px-4 py-2.5 rounded-lg shadow-md hover:shadow-emerald-500/10 transition cursor-pointer">
                      Create Gap Analysis Audit &rarr;
                    </button>
                    <button onClick={() => setActiveTab("flask_info")} className="bg-slate-800 hover:bg-slate-700 text-white text-xs font-semibold border border-slate-700 px-4 py-2.5 rounded-lg transition cursor-pointer">
                      Inspect Flask Backend Source Code
                    </button>
                  </div>
                </div>
              </div>

              {/* Statutory Framework Modules Grid cards */}
              <div>
                <h3 className="text-sm font-extrabold text-slate-900 uppercase tracking-widest font-mono mb-4">Regulatory Modules Under Evaluation</h3>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                  
                  <div className="bg-white rounded-2xl p-6 border border-slate-200">
                    <span className="text-xs bg-emerald-50 text-emerald-700 font-bold px-2 py-0.5 rounded font-mono">EDO STATE</span>
                    <h4 className="text-sm font-bold text-slate-900 mt-2.5">Edo State Digital Policy</h4>
                    <p className="text-[11px] text-slate-500 mt-1 lines-clamp-3">Subnational directive governing local metadata storage partitions, public citizen registration privacy, and bi-annual systems audit filings.</p>
                  </div>

                  <div className="bg-white rounded-2xl p-6 border border-slate-200">
                    <span className="text-xs bg-indigo-50 text-indigo-700 font-bold px-2 py-0.5 rounded font-mono">NDPA 2023</span>
                    <h4 className="text-sm font-bold text-slate-900 mt-2.5">Nigeria Data Protection Act</h4>
                    <p className="text-[11px] text-slate-500 mt-1 lines-clamp-3">The prime national law establishing lawful consent boundaries, mandating the registration of Data Protection Officers, and enforcing DPIAs.</p>
                  </div>

                  <div className="bg-white rounded-2xl p-6 border border-slate-200">
                    <span className="text-xs bg-teal-50 text-teal-700 font-bold px-2 py-0.5 rounded font-mono">NDPR 2019</span>
                    <h4 className="text-sm font-bold text-slate-900 mt-2.5">Data Privacy Regulations</h4>
                    <p className="text-[11px] text-slate-500 mt-1 lines-clamp-3">Lays the constitutional rules for public data disclosure policies, security encryption guidelines, and annual independent external submitting mandates.</p>
                  </div>

                </div>
              </div>

              {/* Sample file preview banner */}
              <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
                <h3 className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-3">Pre-Loaded Policy Checklist Draft for Instant Evaluative Testing</h3>
                <div className="bg-slate-50 rounded-xl p-4 border border-slate-100 font-mono text-[11px] text-slate-600 leading-relaxed max-h-32 overflow-y-auto">
                  {documents[0]?.content || "No sample documents currently preloaded."}
                </div>
                <div className="mt-3 text-[10px] text-slate-400 flex items-center space-x-1">
                  <Info className="h-3 w-3 text-emerald-500" />
                  <span>By default, this sample includes typical start-up privacy omissions to trigger clear compliance alerts.</span>
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: DOCUMENTS FILE STORAGE */}
          {activeTab === "documents" && (
            <div className="space-y-8 animate-fade-in">
              {currentUser?.role !== "user" ? (
                // ADMIN ROLE VIEW: Manage Regulations AND Corporate Drafts
                <>
                  <div className="bg-slate-100 border border-slate-200 p-1.5 rounded-2xl flex space-x-1 max-w-md">
                    <button
                      onClick={() => setAdminDocTabMode("regulations")}
                      className={`flex-1 text-center py-2 rounded-xl text-xs font-bold transition cursor-pointer ${
                        adminDocTabMode === "regulations" 
                          ? "bg-slate-950 text-white shadow" 
                          : "text-slate-650 hover:text-slate-900"
                      }`}
                    >
                      ⚖️ Configure Regulations Data
                    </button>
                    <button
                      onClick={() => setAdminDocTabMode("corporate")}
                      className={`flex-1 text-center py-2 rounded-xl text-xs font-bold transition cursor-pointer ${
                        adminDocTabMode === "corporate" 
                          ? "bg-slate-950 text-white shadow" 
                          : "text-slate-650 hover:text-slate-900"
                      }`}
                    >
                      🏢 Corporate Dummy Drafts
                    </button>
                  </div>

                  {adminDocTabMode === "regulations" ? (
                    // ADMIN SUB-TAB: CONFIGURE STATE LAWS & DIRECTIVES
                    <div className="space-y-6">
                      <div className="bg-white border border-slate-200 rounded-3xl p-6 shadow-sm space-y-6">
                        <div>
                          <h2 className="text-base font-extrabold text-slate-900">National Data Protection Regulatory Source Management</h2>
                          <p className="text-xs text-slate-500 mt-1">
                            Manage versioned NDPA 2023 and GAID 2025 sources. New uploads are retained as pending versions; no source or checklist becomes active without explicit administrator review and approval.
                          </p>
                        </div>

                        {regFeedback && (
                          <div className={`p-4 rounded-xl text-xs leading-relaxed border ${
                            regFeedback.type === "success" 
                              ? "bg-emerald-50 text-emerald-800 border-emerald-200" 
                              : "bg-rose-50 text-rose-800 border-rose-200"
                          }`}>
                            {regFeedback.type === "success" ? "✓" : "⚠️"} {regFeedback.message}
                          </div>
                        )}

                        <form onSubmit={handleSaveRegulation} className="space-y-5">
                          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                            <div>
                              <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider font-mono mb-1.5">1. Regulatory Instrument</label>
                              <select value={selectedRegFramework} onChange={(e) => setSelectedRegFramework(e.target.value)} className="w-full text-xs px-3.5 py-3 rounded-xl border border-slate-200 bg-white font-medium text-slate-800">
                                <option value="ndpa_2023">Nigeria Data Protection Act 2023</option>
                                <option value="gaid_2025">GAID 2025</option>
                              </select>
                            </div>
                            <div>
                              <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider font-mono mb-1.5">2. Source Version Label</label>
                              <input type="text" required maxLength={80} placeholder="e.g. official-2025-revision-1" value={regVersionLabel} onChange={(e) => setRegVersionLabel(e.target.value)} className="w-full text-xs px-3.5 py-3 rounded-xl border border-slate-200" />
                            </div>
                            <div>
                              <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider font-mono mb-1.5">3. Source Filename (text mode)</label>
                              <input type="text" placeholder="official_source.pdf" value={regFileName} onChange={(e) => setRegFileName(e.target.value)} className="w-full text-xs px-3.5 py-3 rounded-xl border border-slate-200" />
                            </div>
                          </div>
                          <div>
                            <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider font-mono mb-1.5">4. Upload official source document</label>
                            <input type="file" accept=".pdf,.docx,.xlsx,.xls,.csv" onChange={(e) => setRegSourceFile(e.target.files?.[0] || null)} className="w-full text-xs px-3.5 py-3 rounded-xl border border-slate-200 bg-white" />
                            <p className="text-[10px] text-slate-400 mt-1.5">PDF, DOCX, XLSX, XLS and CSV are supported. PDF extraction includes OCR where configured. Alternatively, paste extracted source text below.</p>
                          </div>
                          <div>
                            <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider font-mono mb-1.5">Or provide source text</label>
                            <textarea rows={6} placeholder="Paste extracted text from the official NDPA or GAID source. Do not enter guessed legal provisions." value={regFileContent} onChange={(e) => setRegFileContent(e.target.value)} disabled={!!regSourceFile} className="w-full text-xs px-3.5 py-3 rounded-xl border border-slate-200 font-mono leading-relaxed" />
                          </div>
                          <button type="submit" disabled={isSavingReg} className="bg-emerald-600 hover:bg-emerald-550 text-slate-950 text-xs font-bold px-6 py-3 rounded-xl shadow transition disabled:opacity-50 cursor-pointer uppercase tracking-wider flex items-center space-x-1.5">
                            {isSavingReg ? <><RefreshCw className="h-3 w-3 animate-spin md:mr-1" /><span>Saving Pending Version...</span></> : <><Upload className="h-3.5 w-3.5" /><span>Upload Version for Review</span></>}
                          </button>
                        </form>
                      </div>

                      <div className="bg-white border border-slate-200 rounded-3xl p-6 shadow-sm">
                        <h3 className="text-xs font-bold text-slate-500 uppercase tracking-wider font-mono mb-4">Active Regulatory Benchmarks</h3>
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                          {regulationsData?.metadata && Object.keys(regulationsData.metadata).map((key) => {
                            const meta = regulationsData.metadata[key];
                            return (
                              <div key={key} className="p-4 bg-slate-50 rounded-2xl border border-slate-150 space-y-1">
                                <span className="text-[9px] uppercase font-extrabold font-mono px-1.5 py-0.5 rounded bg-blue-100 text-blue-700">{key.toUpperCase()}</span>
                                <h4 className="font-bold text-slate-950 text-xs pt-1">{meta.instrumentName || key}</h4>
                                <p className="text-[10px] text-slate-500 truncate">{meta.filename || "No active source version"}</p>
                                <div className="pt-2 text-[9px] text-slate-400 flex justify-between uppercase font-mono">
                                  <span>{meta.versionLabel || "Not configured"}</span><span>{meta.status}</span>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>

                      <div className="bg-white border border-slate-200 rounded-3xl p-6 shadow-sm space-y-4">
                        <div>
                          <h3 className="text-xs font-bold text-slate-500 uppercase tracking-wider font-mono">Retained Source Versions</h3>
                          <p className="text-[10px] text-slate-500 mt-1">Versions remain pending until source review, checklist revision, checklist approval and explicit activation are completed.</p>
                        </div>
                        {(regulationsData?.versions || []).length === 0 ? <p className="text-xs text-slate-500">No regulatory source versions have been uploaded.</p> : (
                          <div className="space-y-3">
                            {(regulationsData?.versions || []).map((source: any) => {
                              const related = (regulationsData?.checklist_versions || []).filter((item: any) => item.source_version_id === source.id);
                              const proposal = related.find((item: any) => item.status === "proposed");
                              const approvedChecklist = related.some((item: any) => item.status === "approved");
                              return (
                                <div key={source.id} className="border border-slate-200 rounded-xl p-4 space-y-3">
                                  <div className="flex flex-wrap items-center justify-between gap-2">
                                    <div>
                                      <p className="text-xs font-bold text-slate-900">{source.instrument_key.toUpperCase()} · {source.version_label}</p>
                                      <p className="text-[10px] text-slate-500">{source.original_filename} · {source.extracted_character_count} extracted characters</p>
                                    </div>
                                    <span className="text-[9px] uppercase font-bold px-2 py-1 rounded bg-slate-100 text-slate-700">{source.status}</span>
                                  </div>
                                  <div className="flex flex-wrap gap-2">
                                    {source.status === "pending_review" && <button type="button" onClick={() => reviewRegulatorySource(source.id)} className="text-[10px] font-bold px-3 py-2 rounded-lg bg-blue-50 text-blue-700 border border-blue-200">Approve Source</button>}
                                    {proposal && <button type="button" onClick={() => { setSelectedChecklistId(proposal.id); setRegChecklistDraft(JSON.stringify(proposal.proposal, null, 2)); }} className="text-[10px] font-bold px-3 py-2 rounded-lg bg-amber-50 text-amber-800 border border-amber-200">Load Checklist Proposal #{proposal.id}</button>}
                                    {proposal?.generated_by === "admin_reviewed" && <button type="button" onClick={() => reviewRegulatoryChecklist(proposal.id)} className="text-[10px] font-bold px-3 py-2 rounded-lg bg-blue-50 text-blue-700 border border-blue-200">Approve Checklist</button>}
                                    {source.status === "approved" && approvedChecklist && <button type="button" onClick={() => activateRegulatorySource(source.id)} className="text-[10px] font-bold px-3 py-2 rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200">Activate Approved Versions</button>}
                                  </div>
                                  {related.map((item: any) => <p key={item.id} className="text-[10px] text-slate-500">Checklist #{item.id}: {item.status} · {item.generated_by}</p>)}
                                </div>
                              );
                            })}
                          </div>
                        )}
                        {selectedChecklistId && (
                          <div className="border-t border-slate-200 pt-4 space-y-3">
                            <h4 className="text-xs font-bold text-slate-900">Review and revise checklist proposal #{selectedChecklistId}</h4>
                            <p className="text-[10px] text-slate-500">Replace text-diff segments with assessment criteria. Each criterion needs a verified source reference, policy type, risk level and weight. Do not guess statutory references.</p>
                            <textarea rows={10} value={regChecklistDraft} onChange={(e) => setRegChecklistDraft(e.target.value)} className="w-full text-[10px] font-mono px-3 py-3 rounded-xl border border-slate-200" />
                            <div className="flex flex-wrap gap-2">
                              <button type="button" onClick={reviseRegulatoryChecklist} className="text-[10px] font-bold px-4 py-2.5 rounded-lg bg-slate-900 text-white">Save Reviewed Criteria</button>
                              <button type="button" onClick={() => { setSelectedChecklistId(null); setRegChecklistDraft("[]"); }} className="text-[10px] font-bold px-4 py-2.5 rounded-lg bg-slate-100 text-slate-700">Close Editor</button>
                            </div>
                            <p className="text-[10px] text-slate-400">Required JSON fields: criterion_id, title, requirement, legal_reference, policy_type, risk_level, weight. policy_type: external_privacy_policy, internal_data_protection_policy or both. risk_level: high, medium or low.</p>
                          </div>
                        )}
                      </div>

                    </div>
                  ) : (
                    // ADMIN SUB-TAB: CORPORATE DRAFTS SANDBOX
                    <div className="space-y-6">
                      <div className="bg-white border border-slate-200 rounded-3xl p-6 shadow-sm">
                        <h2 className="text-base font-extrabold text-slate-900">Configure Sandbox Dummy Policies</h2>
                        <p className="text-xs text-slate-500 mt-1">Preload sample handbook files or write mock company policies to test and verify auditing workflows.</p>

                        <form onSubmit={handleUploadPolicy} className="mt-6 space-y-5">
                          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                            <div className="md:col-span-1">
                              <label className="block text-xs font-semibold text-slate-700 mb-1.5">Policy Filename</label>
                              <input 
                                type="text" 
                                required 
                                placeholder="sample_privacy_draft.docx"
                                value={newFileName}
                                onChange={(e) => setNewFileName(e.target.value)}
                                className="w-full text-xs px-3.5 py-2.5 rounded-xl border border-slate-200 focus:border-slate-900 focus:outline-none"
                              />
                            </div>
                            <div className="md:col-span-3">
                              <label className="block text-xs font-semibold text-slate-700 mb-1.5">Draft Text Content (Can be left blank / empty to evaluate omitted/fail states)</label>
                              <textarea 
                                rows={3}
                                placeholder="Paste the mock policy text, or leave blank to test 0% compliance performance certification..."
                                value={newFileContent}
                                onChange={(e) => setNewFileContent(e.target.value)}
                                className="w-full text-xs px-3.5 py-2.5 rounded-xl border border-slate-200 focus:border-slate-900 focus:outline-none"
                              />
                            </div>
                          </div>
                          <button 
                            type="submit" 
                            disabled={isUploading}
                            className="bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold px-5 py-2.5 rounded-xl transition disabled:opacity-50 cursor-pointer"
                          >
                            {isUploading ? "Uploading..." : "Save Sandbox Draft Document"}
                          </button>
                        </form>
                      </div>

                      {/* Doc list */}
                      <div className="bg-white border border-slate-200 rounded-3xl p-6 shadow-sm">
                        <h3 className="text-sm font-bold text-slate-900 mb-4 pb-3 border-b border-slate-100">Sandbox Document Registry</h3>
                        {documents.length > 0 ? (
                          <div className="divide-y divide-slate-100">
                            {documents.map((doc) => (
                              <div key={doc.id} className="py-3.5 flex items-center justify-between text-xs">
                                <div className="flex items-center space-x-3">
                                  <FileText className="h-4.5 w-4.5 text-slate-400" />
                                  <div>
                                    <p className="font-bold text-slate-900">{doc.filename}</p>
                                    <p className="text-[10px] text-slate-400 font-mono mt-0.5">Uploaded: {doc.uploadedAt} • {doc.content.trim().length === 0 ? "⚠️ Completely Empty" : `${doc.content.length} characters`}</p>
                                  </div>
                                </div>
                                <div className="flex items-center space-x-3">
                                  <span className="bg-emerald-50 text-emerald-700 px-2 py-0.5 rounded font-medium">Ready</span>
                                  <button 
                                    onClick={() => deleteDocument(doc.id)}
                                    className="text-rose-500 hover:text-rose-700 transition cursor-pointer"
                                  >
                                    <Trash2 className="h-4 w-4" />
                                  </button>
                                </div>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <div className="text-center py-10 text-slate-400 text-xs">No documents listed. Paste your handbook paragraphs above to start.</div>
                        )}
                      </div>
                    </div>
                  )}
                </>
              ) : (
                // STANDARD USER VIEW: Only upload THEIR organisation specific policy
                <div className="space-y-6 animate-fade-in">
                  <div className="bg-slate-900 text-white rounded-3xl p-8 shadow-md border border-slate-800">
                    <span className="text-[9px] uppercase tracking-wider font-mono text-emerald-400 font-bold block mb-1">Compliance Officer Desk</span>
                    <h2 className="text-xl font-extrabold text-white">Upload Your Organization Policy Draft</h2>
                    <p className="text-xs text-slate-300 mt-1 max-w-2xl leading-relaxed">
                      Edo Compliance Copilot evaluates your files directly against active regulatory acts: **Nigeria Data Protection Act (NDPA) 2023**, **Nigeria Data Protection Regulation (NDPR) 2019**, and **Edo State Digital Policy**.
                    </p>
                  </div>

                  <div className="bg-white border border-slate-200 rounded-3xl p-6 shadow-sm">
                    <h3 className="text-sm font-bold text-slate-900 mb-2">Organization Policy Submission Portal</h3>
                    <p className="text-xs text-slate-500 mb-5">
                      Write or paste your exact company privacy notices, guidelines, or bylaws text here. 
                      <strong> To evaluate a completely blank or omitted status, leave the text content empty</strong> and click submit to trigger gap indicators.
                    </p>

                    <form onSubmit={handleUploadPolicy} className="space-y-4">
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                        <div>
                          <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider font-mono mb-1.5">File Identifier Name</label>
                          <input 
                            type="text" 
                            required 
                            placeholder={`${currentUser?.organization_name?.toLowerCase().replace(/\s+/g, '_') || 'corp'}_data_bylaws.docx`}
                            value={newFileName}
                            onChange={(e) => setNewFileName(e.target.value)}
                            className="w-full text-xs px-3.5 py-3 rounded-xl border border-slate-200 focus:border-slate-900 focus:outline-none placeholder-slate-400"
                          />
                        </div>
                        <div className="md:col-span-2">
                          <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider font-mono mb-1.5 font-mono">My Policy Code Content (Leave blank to measure gap performance certificate with 0% score)</label>
                          <textarea 
                            rows={3}
                            placeholder="Our company processes citizen addresses and cookies. We store these records in general database buckets..."
                            value={newFileContent}
                            onChange={(e) => setNewFileContent(e.target.value)}
                            className="w-full text-xs px-3.5 py-3 rounded-xl border border-slate-200 focus:border-slate-900 focus:outline-none"
                          />
                        </div>
                      </div>

                      <button 
                        type="submit" 
                        disabled={isUploading}
                        className="bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold px-6 py-3 rounded-xl transition disabled:opacity-50 cursor-pointer flex items-center space-x-1.5"
                      >
                        <Upload className="h-4 w-4" />
                        <span>{isUploading ? "Uploading..." : "Save Organization Policy"}</span>
                      </button>
                    </form>
                  </div>

                  {/* Corporate Documents list */}
                  <div className="bg-white border border-slate-200 rounded-3xl p-6 shadow-sm">
                    <h3 className="text-sm font-bold text-slate-900 mb-4 pb-3 border-b border-slate-100">Registered Corporate Policies</h3>
                    
                    {documents.length > 0 ? (
                      <div className="divide-y divide-slate-100">
                        {documents.map((doc) => (
                          <div key={doc.id} className="py-3.5 flex items-center justify-between text-xs">
                            <div className="flex items-center space-x-3">
                              <FileText className="h-4.5 w-4.5 text-indigo-500" />
                              <div>
                                <p className="font-bold text-slate-900">{doc.filename}</p>
                                <p className="text-[10px] text-slate-400 font-mono mt-0.5">
                                  State: Registered • Uploaded: {doc.uploadedAt} • {doc.content.trim().length === 0 ? "⚠️ COMPLETELY EMPTY MANUAL (Evaluating Gap Checks)" : `${doc.content.length} characters of draft text loaded`}
                                </p>
                              </div>
                            </div>
                            <div className="flex items-center space-x-3">
                              <span className={`px-2 py-0.5 rounded text-[10px] font-semibold border ${
                                doc.content.trim().length === 0 
                                  ? "bg-rose-50 text-rose-700 border-rose-200" 
                                  : "bg-emerald-50 text-emerald-700 border-emerald-200"
                              }`}>
                                {doc.content.trim().length === 0 ? "Blank Draft" : "Status Ready"}
                              </span>
                              <button 
                                onClick={() => deleteDocument(doc.id)}
                                className="text-slate-400 hover:text-rose-600 transition cursor-pointer"
                                title="Remove corporate policy draft"
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="text-center py-12 text-slate-400">
                        <FileText className="h-10 w-10 mx-auto text-slate-300 mb-2" />
                        <p className="text-xs font-medium">No Organization Policy Draft Uploaded yet.</p>
                        <p className="text-[10px] text-slate-400 mt-1">Please register your handbook statements above to request state RAG analysis results.</p>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {activeTab === "paid_assessment" && (
            <div className="space-y-4 animate-fade-in">
              <div><h1 className="text-xl font-extrabold text-slate-900">Paid Compliance Assessment</h1><p className="mt-1 text-xs text-slate-500">Organisation profile, separate policy evidence, Paystack checkout and NDPA 2023 / GAID 2025 assessment.</p></div>
              <PaidAssessment csrfToken={csrfToken} isAdmin={currentUser?.role !== "user"} />
            </div>
          )}

          {/* TAB 3: DYNAMIC COMPARATIVE AUDITING */}
          {activeTab === "audit" && (
            <div className="space-y-8 animate-fade-in">
              <div className="bg-white border border-slate-200 rounded-3xl p-6 shadow-sm">
                <h2 className="text-lg font-bold text-slate-900">Run Intelligent AI Gap Analysis</h2>
                <p className="text-xs text-slate-500 mt-1">Verify dynamic compliance mapping. Our AI engines will check your uploaded corporate policies against state-mandated matrices.</p>

                <div className="mt-6 grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">1. Choose Saved Corporate Policy File</label>
                    <select 
                      value={selectedDocId} 
                      onChange={(e) => setSelectedDocId(e.target.value)}
                      className="w-full text-xs px-3.5 py-3 rounded-xl border border-slate-300 focus:outline-none bg-white font-medium text-slate-700"
                    >
                      <option value="">-- Select Corporate Draft --</option>
                      {documents.map((d) => (
                        <option value={d.id} key={d.id}>
                          {d.filename} {d.content.trim().length === 0 ? "(Blank Document)" : ""}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">2. Choose Assessment Framework Reference</label>
                    <select 
                      value={selectedFramework} 
                      onChange={(e) => setSelectedFramework(e.target.value)}
                      className="w-full text-xs px-3.5 py-3 rounded-xl border border-slate-300 focus:outline-none bg-white font-medium text-slate-700"
                    >
                      <option value="edo_digital">Edo State Digital Policy</option>
                      <option value="ndpa_2023">Nigeria Data Protection Act (NDPA) 2023</option>
                      <option value="ndpr_2019">Nigeria Data Protection Regulation (NDPR) 2019</option>
                    </select>
                  </div>
                </div>

                <div className="mt-6">
                  <button 
                    onClick={handleRunAudit}
                    disabled={isAnalyzing || !selectedDocId}
                    className="bg-emerald-600 hover:bg-emerald-500 text-slate-950 text-xs font-bold px-6 py-3 rounded-xl shadow-md transition disabled:opacity-50 cursor-pointer uppercase tracking-wider flex items-center space-x-2"
                  >
                    {isAnalyzing && <RefreshCw className="h-4 w-4 animate-spin md:mr-1" />}
                    <span>{isAnalyzing ? "Comparing Gaps with Gemini..." : "Execute Comparative Alignment Check &rarr;"}</span>
                  </button>
                </div>
              </div>

              {/* Detailed Live Score results and Certificate */}
              {currentAudit && (
                <div className="space-y-8">
                  {/* Export Controls Bar */}
                  <div className="bg-slate-900 border border-slate-800 text-white p-4 rounded-3xl flex flex-col sm:flex-row justify-between items-center gap-4 shadow-md">
                    <div className="flex items-center space-x-3">
                      <Shield className="h-5 w-5 text-emerald-400 shrink-0" />
                      <div>
                        <h4 className="text-xs font-black uppercase tracking-wider font-mono text-emerald-400">Boardroom Quality Report Configured</h4>
                        <p className="text-[10px] text-slate-350">Download your dynamic subnational alignment certificate and priority remediation checklist instantly.</p>
                      </div>
                    </div>
                    
                    <button
                      onClick={downloadAuditAsPDF}
                      className="bg-emerald-600 hover:bg-emerald-555 text-slate-950 text-[11px] font-extrabold uppercase px-5 py-2.5 rounded-xl transition flex items-center space-x-2 shadow cursor-pointer justify-center w-full sm:w-auto tracking-wider font-mono"
                    >
                      <Download className="h-4 w-4 shrink-0" />
                      <span>Download Option (PDF)</span>
                    </button>
                  </div>

                  {/* Compliance Certificate Card */}
                  <div className="bg-slate-50 border-4 border-double border-slate-300 rounded-3xl p-8 relative overflow-hidden shadow-md text-slate-800 font-sans" id="performance_certificate">
                    <div className="absolute top-0 right-0 w-32 h-32 bg-emerald-500/5 rounded-full blur-2xl transform translate-x-8 -translate-y-8"></div>
                    <div className="absolute bottom-0 left-0 w-32 h-32 bg-indigo-500/5 rounded-full blur-2xl transform -translate-x-8 translate-y-8"></div>
                    
                    <div className="text-center space-y-5">
                      <div className="flex justify-center">
                        <div className="h-16 w-16 bg-white rounded-full border-4 border-emerald-100 flex items-center justify-center text-3xl shadow-sm text-emerald-600 font-serif">
                          ★
                        </div>
                      </div>
                      
                      <div>
                        <span className="text-[9px] uppercase font-bold tracking-widest font-mono text-slate-500 block mb-1">Edo Compliance Copilot Network</span>
                        <h3 className="text-xl font-extrabold text-slate-900 tracking-tight font-sans uppercase">Certificate of Gap & Compliance Performance</h3>
                      </div>

                      <div className="border-y border-slate-200 py-5 my-2">
                        <p className="text-xs text-slate-400 uppercase font-mono tracking-wider">This officially registers evaluation metrics for</p>
                        <p className="text-lg font-black text-slate-900 mt-1.5 uppercase tracking-wide">
                          {currentUser?.organization_name || "Seeded Compliance Sandbox Org"}
                        </p>
                        <p className="text-xs text-slate-500 font-mono mt-1">
                          File Reference: <span className="font-bold underline">{currentAudit.documentName}</span>
                        </p>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 max-w-3xl mx-auto">
                        <div className="p-4 bg-white border border-slate-200 rounded-2xl text-center shadow-sm">
                          <span className="text-[9px] uppercase tracking-wider font-mono text-slate-400 font-bold block">Assessed Framework</span>
                          <span className="text-xs font-extrabold text-slate-800 block mt-1.5 leading-tight">
                            {currentAudit.framework === "edo_digital" ? "Edo State Digital Policy" : currentAudit.framework === "ndpa_2023" ? "NDPA 2023" : "NDPR 2019"}
                          </span>
                        </div>

                        <div className="p-4 bg-slate-950 text-white rounded-2xl text-center shadow-md border border-slate-800">
                          <span className="text-[9px] uppercase tracking-wider font-mono text-slate-400 font-bold block">Performance Score</span>
                          <span className="text-3xl font-black font-mono text-emerald-400 block mt-1.5">{currentAudit.overall_score}%</span>
                        </div>

                        <div className="p-4 bg-white border border-slate-200 rounded-2xl text-center shadow-sm">
                          <span className="text-[9px] uppercase tracking-wider font-mono text-slate-400 font-bold block">Compliance Tier</span>
                          <span className={`text-xs font-black block mt-1.5 uppercase ${
                            currentAudit.overall_score >= 85 ? "text-emerald-700" :
                            currentAudit.overall_score >= 50 ? "text-amber-600" :
                            "text-rose-600 text-rose-700"
                          }`}>
                            {currentAudit.overall_score >= 85 ? "Excellent Alignment" :
                             currentAudit.overall_score >= 50 ? "Satisfactory Alignment" :
                             "Requires Broad Remediation"}
                          </span>
                        </div>
                      </div>

                      <div className="pt-3 text-left max-w-xl mx-auto space-y-2 text-slate-700 text-xs">
                        <p className="font-bold text-slate-900 text-[10px] uppercase font-mono tracking-wider text-center border-b border-slate-100 pb-1.5 mb-2">Priority Remediation Roadmap & Actions to reach 100%:</p>
                        
                        {currentAudit.report_data && currentAudit.report_data.length > 0 ? (
                          <div className="space-y-2 mt-2">
                            {currentAudit.report_data.slice(0, 3).map((f: any, idx: number) => (
                              <div key={idx} className="bg-white/70 p-3 rounded-lg border border-slate-200 text-[11px] leading-relaxed">
                                <span className={`text-[8px] uppercase font-bold font-mono px-1 rounded mr-2 border ${
                                  f.priority === "Critical" || f.priority === "High" ? "bg-rose-50 text-rose-700 border-rose-200" : "bg-amber-50 text-amber-700 border-amber-100"
                                }`}>
                                  {f.priority}
                                </span>
                                <strong>{f.gap}</strong>: {f.action}
                              </div>
                            ))}
                          </div>
                        ) : (
                          <div className="text-center text-emerald-800 bg-emerald-50/50 p-4 rounded-xl border border-emerald-100/50 font-bold">
                            ✓ Your corporate policy meets 100% compliance standards. No gaps or omissions outstanding!
                          </div>
                        )}
                      </div>

                      <div className="pt-5 flex flex-col md:flex-row justify-between items-center gap-2 border-t border-slate-200 text-[10px] text-slate-400 font-mono">
                        <span>Evaluation Stamp: {currentAudit.id}</span>
                        <span>Audited: {currentAudit.createdAt} • Edo State Digital Innovation Agency</span>
                      </div>
                    </div>
                  </div>

                  {/* Complete looping list details */}
                  <div className="space-y-4">
                    <h3 className="text-sm font-extrabold text-slate-900 uppercase tracking-wider font-mono">All Gap Remediation findings</h3>
                    
                    {currentAudit.report_data && currentAudit.report_data.map((f: any, i: number) => {
                      const isCritical = f.priority === "Critical" || f.priority === "High";
                      return (
                        <div key={i} className="bg-white border border-slate-200 rounded-2xl p-5 hover:border-slate-300 transition space-y-4">
                          <div className="flex items-center justify-between border-b border-slate-50 pb-2.5">
                            <h4 className="text-xs font-bold text-slate-900">Checkpoint: {f.gap}</h4>
                            <span className={`text-[9px] uppercase font-bold font-mono px-2 py-0.5 rounded border ${isCritical ? "bg-rose-50 text-rose-700 border-rose-200" : "bg-amber-50 text-amber-700 border-amber-200"}`}>
                              {f.priority} Risk
                            </span>
                          </div>
                          
                          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 text-[11px] leading-relaxed">
                            <div className="md:col-span-1 text-slate-400 font-semibold uppercase font-mono text-[9px]">Statutory Clause:</div>
                            <div className="md:col-span-3 text-slate-800">{f.requirement}</div>
                          </div>

                          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 text-[11px] leading-relaxed">
                            <div className="md:col-span-1 text-slate-400 font-semibold uppercase font-mono text-[9px]">Identified Omissions:</div>
                            <div className="md:col-span-3 text-rose-600 font-semibold">{f.missing}</div>
                          </div>

                          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 text-[11px] leading-relaxed">
                            <div className="md:col-span-1 text-emerald-800 font-semibold uppercase font-mono text-[9px]">Remediation Step:</div>
                            <div className="md:col-span-3 text-emerald-800 bg-emerald-50/50 p-3 rounded-lg border border-emerald-100/35 font-medium">{f.action}</div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 4: RAG INTERACTIVE CHAT */}
          {activeTab === "chat" && (
            <div className="bg-white border border-slate-200 rounded-2xl shadow-sm h-[500px] flex flex-col justify-between overflow-hidden animate-fade-in">
              
              {/* Header profile details */}
              <div className="px-5 py-4 border-b border-slate-100 bg-slate-50 flex items-center justify-between">
                <div>
                  <h3 className="text-xs font-extrabold text-slate-900 tracking-wider flex items-center space-x-1.5">
                    <Bot className="h-4 w-4 text-emerald-500" />
                    <span>REGULATORY RAG CONSULTATION DESK</span>
                  </h3>
                  <p className="text-[10px] text-slate-400 ont-mono">Grounded live citations matching Edo State citizen rules and federal NDPA laws.</p>
                </div>
                
                {/* select scope filters */}
                <select 
                  value={chatFramework} 
                  onChange={(e) => setChatFramework(e.target.value)}
                  className="text-[10px] px-2.5 py-1.5 rounded-lg border border-slate-300 focus:outline-none bg-white font-medium text-slate-600"
                >
                  <option value="edo_digital">Edo Digital Laws</option>
                  <option value="ndpa_2023">Federal NDPA 2023</option>
                  <option value="ndpr_2019">Federal NDPR 2019</option>
                </select>
              </div>

              {/* Scrollable messages history container */}
              <div className="flex-grow p-6 overflow-y-auto space-y-4">
                {chatMessages.length > 0 ? (
                  chatMessages.map((msg) => (
                    <div key={msg.id} className={`flex ${msg.sender === "user" ? "justify-end" : "justify-start"} animate-fade-in`}>
                      <div className={`p-4 rounded-xl text-xs max-w-xl leading-relaxed ${msg.sender === "user" ? "bg-indigo-600 text-white" : "bg-slate-50 border border-slate-100 text-slate-800"}`}>
                        <p className="whitespace-pre-line">{msg.text}</p>
                        
                        {/* citations loop */}
                        {msg.citations && msg.citations.length > 0 && (
                          <div className="mt-3 pt-2.5 border-t border-slate-200/50">
                            <p className="text-[9px] font-bold text-slate-400 uppercase font-mono tracking-wider mb-1">Citations:</p>
                            <div className="space-y-1">
                              {msg.citations.map((c: any, ci: number) => (
                                <div key={ci} className="bg-white/80 p-1.5 rounded border border-slate-200/60 text-[9px] text-slate-500 font-mono">
                                  <span className="text-emerald-700 bg-emerald-50 px-1 rounded mr-1 font-bold">[{c.ref_id}]</span>
                                  <span>Segment {c.segment}: {c.text_snippet}</span>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        <span className="block text-[8px] mt-1.5 text-right text-slate-400 font-mono">{msg.timestamp}</span>
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="text-center py-20 text-slate-400 flex flex-col items-center justify-center">
                    <Bot className="h-10 w-10 mb-3 text-slate-300" />
                    <h4 className="font-bold text-slate-600">Copilot Counseling Bot Awake</h4>
                    <p className="text-xs text-slate-500 max-w-sm mt-1">Ask questions regarding legal consent rules, metadata logging limits, or fine structures inside Nigeria.</p>
                  </div>
                )}
              </div>

              {/* Chat formulation form box */}
              <div className="p-4 border-t border-slate-100 bg-slate-50">
                <form onSubmit={handleSendQuery} className="flex items-center space-x-2 m-0">
                  <input 
                    type="text" 
                    required
                    placeholder="e.g. Do we need an appointed DPO under the NDPA 2023?"
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    className="flex-grow text-xs px-3 py-2.5 rounded-lg border border-slate-300 focus:border-slate-800 focus:outline-none bg-white font-medium"
                    disabled={isChatting}
                  />
                  <button 
                    type="submit" 
                    className="bg-emerald-600 hover:bg-emerald-500 text-slate-950 px-4 py-2.5 rounded-lg text-xs font-bold transition uppercase tracking-wide cursor-pointer"
                    disabled={isChatting}
                  >
                    {isChatting ? "Querying..." : "Send"}
                  </button>
                </form>
              </div>

            </div>
          )}

          {/* TAB 5: PYTHON CODE VIEW DETAILED DESK */}
          {activeTab === "flask_info" && (
            <div className="space-y-8 animate-fade-in">
              <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
                <h2 className="text-lg font-bold text-slate-900 flex items-center space-x-2">
                  <span className="text-xl">🐍</span>
                  <span>Edo Compliance Copilot Python Flask Directory</span>
                </h2>
                <p className="text-xs text-slate-500 mt-1">
                  We have fully generated and compiled the **production Python Flask architecture** inside your workspace directories!
                </p>

                <div className="mt-6 border border-slate-100 rounded-xl divide-y divide-slate-100">
                  <div className="p-4 flex flex-col sm:flex-row sm:items-center justify-between text-xs hover:bg-slate-50/50">
                    <div>
                      <h4 className="font-bold text-slate-800 font-mono">/requirements.txt</h4>
                      <p className="text-[10px] text-slate-400 mt-0.5">Flask, SQLAlchemy, PyPDF2, LangChain, pdfplumber, ChromaDB, ReportLab.</p>
                    </div>
                    <span className="text-[10px] font-mono text-indigo-600 font-bold uppercase mt-2 sm:mt-0">Package Declarations</span>
                  </div>

                  <div className="p-4 flex flex-col sm:flex-row sm:items-center justify-between text-xs hover:bg-slate-50/50">
                    <div>
                      <h4 className="font-bold text-slate-800 font-mono">/app/services/gap_analyzer.py</h4>
                      <p className="text-[10px] text-slate-400 mt-0.5">Compares organizational texts with official targets and outputs structured compliance lists.</p>
                    </div>
                    <span className="text-[10px] font-mono text-emerald-600 font-bold uppercase mt-2 sm:mt-0">Core AI Comparator</span>
                  </div>

                  <div className="p-4 flex flex-col sm:flex-row sm:items-center justify-between text-xs hover:bg-slate-50/50">
                    <div>
                      <h4 className="font-bold text-slate-800 font-mono">/app/services/pdf_generator.py</h4>
                      <p className="text-[10px] text-slate-400 mt-0.5">ReportLab flows compiling formatted, styled scorecards with risk color highlights.</p>
                    </div>
                    <span className="text-[10px] font-mono text-emerald-600 font-bold uppercase mt-2 sm:mt-0">ReportLab Generator</span>
                  </div>

                  <div className="p-4 flex flex-col sm:flex-row sm:items-center justify-between text-xs hover:bg-slate-50/50">
                    <div>
                      <h4 className="font-bold text-slate-800 font-mono">/app/services/rag_engine.py</h4>
                      <p className="text-[10px] text-slate-400 mt-0.5">Consultative RAG orchestrator feeding indexed guidelines context of Nigerian laws to LLM prompts.</p>
                    </div>
                    <span className="text-[10px] font-mono text-emerald-600 font-bold uppercase mt-2 sm:mt-0">Vector Semantic RAG</span>
                  </div>
                </div>

                <div className="mt-6 bg-slate-900 text-white rounded-xl p-5 border border-slate-800 font-mono text-[11px] leading-relaxed space-y-2">
                  <p className="text-emerald-400 font-bold">✨ Running the Flask App Locally:</p>
                  <p className="text-slate-300">1. Install your python virtual environment: <code className="bg-slate-800 px-1.5 py-0.5 text-yellow-300 rounded">python3 -m venv venv</code></p>
                  <p className="text-slate-300">2. Execute dependencies installer: <code className="bg-slate-800 px-1.5 py-0.5 text-yellow-300 rounded">pip install -r requirements.txt</code></p>
                  <p className="text-slate-300">3. Boot development server mapping Port 3000: <code className="bg-slate-800 px-1.5 py-0.5 text-yellow-300 rounded">python run.py</code></p>
                </div>
              </div>
            </div>
          )}

          {/* TAB 6: ADMIN USERS MANAGEMENT (FULL CONTROL) */}
          {activeTab === "users_management" && currentUser?.role !== "user" && (
            <div className="space-y-8 animate-fade-in">
              <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-100">
                  <div>
                    <h2 className="text-lg font-bold text-slate-900 flex items-center space-x-2">
                      <Users className="h-5 w-5 text-purple-600" />
                      <span>Governance: User Directory Management</span>
                    </h2>
                    <p className="text-xs text-slate-500 mt-1">
                      Create and manage database-backed accounts. Deactivation preserves account-linked records and audit history.
                    </p>
                  </div>
                  <span className="self-start sm:self-center text-[10px] font-mono bg-purple-100 text-purple-800 border border-purple-200 rounded-lg px-2.5 py-1 font-bold uppercase tracking-wider">
                    👑 {currentUser.role === "super_admin" ? "Super Admin Console" : "Admin Console"}
                  </span>
                </div>

                {/* Form to Create/Edit User */}
                <form onSubmit={handleSaveUser} className="mt-6 space-y-4 p-5 bg-slate-50/50 rounded-xl border border-slate-100">
                  <h3 className="text-xs font-extrabold text-slate-700 uppercase tracking-wider">
                    {editingUser ? `Editing Account Profile: ${editingUser.full_name}` : "Provision New Flask Account"}
                  </h3>
                  
                  {userFeedback && (
                    <div className={`p-3 rounded-lg text-xs leading-relaxed border ${userFeedback.type === "success" ? "bg-emerald-50 text-emerald-800 border-emerald-200" : "bg-rose-50 text-rose-800 border-rose-200"}`}>
                      {userFeedback.type === "success" ? "✓ " : "⚠️ "}{userFeedback.message}
                    </div>
                  )}

                  <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                    <div>
                      <label className="block text-[10px] font-bold text-slate-500 uppercase font-mono mb-1">Full Name</label>
                      <input 
                        type="text" 
                        required 
                        placeholder="John Doe"
                        value={userFullName}
                        onChange={(e) => setUserFullName(e.target.value)}
                        className="w-full text-xs px-3 py-2 rounded-lg border border-slate-300 focus:border-slate-800 bg-white"
                      />
                    </div>

                    <div>
                      <label className="block text-[10px] font-bold text-slate-500 uppercase font-mono mb-1">Email Address</label>
                      <input 
                        type="email" 
                        required 
                        placeholder="johndoe@agency.gov.ng"
                        value={userEmail}
                        onChange={(e) => setUserEmail(e.target.value)}
                        className="w-full text-xs px-3 py-2 rounded-lg border border-slate-300 focus:border-slate-800 bg-white"
                      />
                    </div>

                    <div>
                      <label className="block text-[10px] font-bold text-slate-500 uppercase font-mono mb-1">Organization</label>
                      <input 
                        type="text" 
                        placeholder="Edo Digital Agency"
                        value={userOrg}
                        onChange={(e) => setUserOrg(e.target.value)}
                        className="w-full text-xs px-3 py-2 rounded-lg border border-slate-300 focus:border-slate-800 bg-white"
                      />
                    </div>

                    <div>
                      <label className="block text-[10px] font-bold text-slate-500 uppercase font-mono mb-1">Security Role</label>
                      <select 
                        value={userRole} 
                        onChange={(e) => setUserRole(e.target.value as UserProfile["role"])}
                        className="w-full text-xs px-3 py-1.5 rounded-lg border border-slate-300 focus:border-slate-800 bg-white font-semibold text-slate-700"
                      >
                        <option value="user">Standard End User</option>
                        {currentUser?.role === "super_admin" && (
                          <>
                            <option value="admin">Administrator</option>
                            <option value="super_admin">Super Administrator</option>
                          </>
                        )}
                      </select>
                    </div>
                    {!editingUser && (
                      <div>
                        <label className="block text-[10px] font-bold text-slate-500 uppercase font-mono mb-1">Initial Password (12+ characters)</label>
                        <input
                          type="password"
                          required
                          minLength={12}
                          autoComplete="new-password"
                          value={userPassword}
                          onChange={(e) => setUserPassword(e.target.value)}
                          placeholder="Set a strong initial password"
                          className="w-full text-xs px-3 py-2 rounded-lg border border-slate-300 focus:border-slate-800 bg-white"
                        />
                      </div>
                    )}
                  </div>

                  <div className="flex items-center space-x-2 pt-1">
                    <button 
                      type="submit" 
                      className="bg-purple-700 hover:bg-purple-600 text-white text-xs font-bold px-4 py-2 rounded-lg transition shadow-md cursor-pointer flex items-center space-x-1.5"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      <span>{editingUser ? "Apply Updates" : "Create Flask Account"}</span>
                    </button>
                    {editingUser && (
                      <button 
                        type="button" 
                        onClick={clearUserForm}
                        className="bg-slate-300 hover:bg-slate-400 text-slate-800 text-xs font-semibold px-4 py-2 rounded-lg transition cursor-pointer"
                      >
                        Cancel
                      </button>
                    )}
                  </div>
                </form>
              </div>

              {/* Live Users Database list table */}
              <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
                <h3 className="text-xs font-extrabold text-slate-550 uppercase tracking-widest font-mono mb-4">
                  Registered Flask Accounts ({allUsers.length})
                </h3>
                
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="bg-slate-100/80 border-b border-slate-200 text-slate-500 uppercase font-mono text-[10px] tracking-wider">
                        <th className="py-3 px-4 font-bold">User Information</th>
                        <th className="py-3 px-4 font-bold">Organization</th>
                        <th className="py-3 px-4 font-bold">Clearance Role</th>
                        <th className="py-3 px-4 font-bold">Account Status</th>
                        <th className="py-3 px-4 font-bold">Enrolled Date</th>
                        <th className="py-3 px-4 font-bold text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 text-slate-700 font-medium">
                      {allUsers.map((u) => {
                        const isSelf = u.id === currentUser?.id;
                        return (
                          <tr key={u.id} className={`hover:bg-slate-50/50 transition ${isSelf ? "bg-purple-50/20" : ""}`}>
                            <td className="py-4 px-4">
                              <div className="flex items-center space-x-2.5">
                                <div className={`h-8 w-8 rounded-full flex items-center justify-center font-bold text-xs uppercase ${u.role === "super_admin" ? "bg-emerald-100 text-emerald-700" : u.role === "admin" ? "bg-purple-100 text-purple-700" : "bg-sky-100 text-sky-700"}`}>
                                  {u.full_name?.charAt(0) || "U"}
                                </div>
                                <div>
                                  <p className="font-bold text-slate-900 flex items-center space-x-1.5">
                                    <span>{u.full_name}</span>
                                    {isSelf && (
                                      <span className="bg-purple-200 text-purple-800 text-[8px] uppercase tracking-wider font-bold px-1 rounded font-mono border border-purple-300">
                                        Current Session
                                      </span>
                                    )}
                                  </p>
                                  <p className="text-[10px] text-slate-400 font-mono mt-0.5">{u.email}</p>
                                </div>
                              </div>
                            </td>
                            <td className="py-4 px-4 text-slate-500 font-semibold">{u.organization_name || "N/A"}</td>
                            <td className="py-4 px-4">
                              <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border uppercase tracking-wider ${u.role === "super_admin" ? "bg-emerald-100 text-emerald-800 border-emerald-200" : u.role === "admin" ? "bg-purple-100 text-purple-850 border-purple-200" : "bg-slate-100 text-slate-800 border-slate-200"}`}>
                                {u.role === "super_admin" ? "Super Admin" : u.role === "admin" ? "Admin" : "User"}
                              </span>
                            </td>
                            <td className="py-4 px-4">
                              <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${u.is_active ? "bg-emerald-50 text-emerald-700 border-emerald-200" : "bg-rose-50 text-rose-700 border-rose-200"}`}>
                                {u.is_active ? "Active" : "Deactivated"}
                              </span>
                            </td>
                            <td className="py-4 px-4 text-slate-400 font-mono">{u.created_at ? new Date(u.created_at).toLocaleDateString() : "N/A"}</td>
                            <td className="py-4 px-4 text-right">
                              <div className="flex items-center justify-end space-x-2">
                                <button 
                                  onClick={() => handleEditUserClick(u)}
                                  className="p-1 px-2 text-indigo-600 hover:text-indigo-900 hover:bg-indigo-50 border border-slate-200/50 rounded transition text-[11px] font-semibold cursor-pointer flex items-center space-x-1"
                                  title="Edit account details"
                                >
                                  <Edit className="h-3 w-3" />
                                  <span>Edit</span>
                                </button>
                                {u.is_active ? (
                                  <button
                                    onClick={() => handleDeleteUser(u.id)}
                                    disabled={isSelf}
                                    className="p-1 px-2 text-rose-600 hover:text-rose-800 hover:bg-rose-50 border border-slate-200/50 rounded transition text-[11px] font-semibold disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer flex items-center space-x-1"
                                    title={isSelf ? "Cannot deactivate yourself" : "Deactivate account without deleting its records"}
                                  >
                                    <ShieldAlert className="h-3 w-3" />
                                    <span>Deactivate</span>
                                  </button>
                                ) : (
                                  <button
                                    onClick={() => handleReactivateUser(u.id)}
                                    className="p-1 px-2 text-emerald-700 hover:text-emerald-900 hover:bg-emerald-50 border border-slate-200/50 rounded transition text-[11px] font-semibold cursor-pointer"
                                    title="Reactivate account"
                                  >
                                    Reactivate
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

        </main>
      </div>
      )}

      <footer className="bg-slate-900 border-t border-slate-800 py-6 text-center text-slate-500 text-xs">
        &copy; 2026 Edo Compliance Copilot. Designed for private & public sector data accountability.
      </footer>
    </div>
  );
}
