import React, { useCallback, useEffect, useState } from "react";

type Props = { csrfToken: string; isAdmin: boolean };
type Organization = {
  legal_name: string; registration_number?: string; industry?: string; website?: string;
  country?: string; state?: string; address?: string; contact_email?: string;
  contact_phone?: string; processing_activities?: string;
};
type PolicyType = "external_privacy_policy" | "internal_data_protection_policy";
type DocumentItem = { id: number; filename: string; policy_type: PolicyType | null; status: string };
type PackageItem = { package_code: string; amount_minor: number; currency: string; description: string };
type Assessment = {
  id: number; overall_score: number; external_policy_score: number;
  internal_policy_score: number; risk_level: string; status: string;
  policy_evidence?: Array<{policy_type: string; is_missing: boolean; score: number; findings: any[]}>;
};

const POLICY_TYPES: { key: PolicyType; label: string }[] = [
  { key: "external_privacy_policy", label: "External Privacy Policy" },
  { key: "internal_data_protection_policy", label: "Internal Data Protection Policy" },
];

const emptyOrganization: Organization = {
  legal_name: "", registration_number: "", industry: "", website: "", country: "Nigeria",
  state: "", address: "", contact_email: "", contact_phone: "", processing_activities: "",
};

export default function PaidAssessment({ csrfToken, isAdmin }: Props) {
  const [organization, setOrganization] = useState<Organization>(emptyOrganization);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [packages, setPackages] = useState<PackageItem[]>([]);
  const [selectedPackage, setSelectedPackage] = useState("");
  const [selectedDocuments, setSelectedDocuments] = useState<Record<PolicyType, string>>({
    external_privacy_policy: "", internal_data_protection_policy: "",
  });
  const [paymentId, setPaymentId] = useState<number | null>(null);
  const [assessment, setAssessment] = useState<Assessment | null>(null);
  const [history, setHistory] = useState<Assessment[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{type: "success" | "error" | "info"; text: string} | null>(null);

  const request = useCallback(async (url: string, options: RequestInit = {}) => {
    const response = await fetch(url, {
      credentials: "include",
      ...options,
      headers: {
        ...(options.headers || {}),
        ...(options.method && options.method !== "GET" ? { "X-CSRF-Token": csrfToken } : {}),
      },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "The request could not be completed.");
    return data;
  }, [csrfToken]);

  const refreshWorkspace = useCallback(async () => {
    const [orgData, docsData, packageResult, historyData] = await Promise.all([
      request("/api/organization"),
      request("/api/documents"),
      request("/api/payments/packages").catch((error: Error) => ({ packages: [], packageError: error.message })),
      request("/api/assessments"),
    ]);
    const packageData = packageResult || { packages: [] };
    if (orgData.organization) setOrganization({ ...emptyOrganization, ...orgData.organization });
    setDocuments(Array.isArray(docsData) ? docsData : []);
    setPackages(packageData.packages || []);
    setHistory(Array.isArray(historyData) ? historyData : []);
    if (!selectedPackage && packageData.packages?.length) setSelectedPackage(packageData.packages[0].package_code);
    if (packageData.packageError) setMessage({ type: "info", text: packageData.packageError });
  }, [request, selectedPackage]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await refreshWorkspace();
        const reference = new URLSearchParams(window.location.search).get("reference");
        if (reference) {
          const verified = await request("/api/payments/verify/" + encodeURIComponent(reference));
          if (verified.verified && verified.payment?.id) {
            if (active) {
              setPaymentId(verified.payment.id);
              setMessage({ type: "success", text: "Payment verified by the server. Select the policy evidence below and run your assessment." });
            }
          } else if (active) {
            setMessage({ type: "info", text: "Payment has not yet been confirmed. You can retry verification after the provider completes processing." });
          }
          window.history.replaceState({}, document.title, window.location.pathname);
        }
      } catch (error: any) {
        if (active) setMessage({ type: "error", text: error.message || "Unable to load assessment workspace." });
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, [refreshWorkspace, request]);

  const saveOrganization = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true); setMessage(null);
    try {
      await request("/api/organization", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(organization),
      });
      await refreshWorkspace();
      setMessage({ type: "success", text: "Organisation profile saved." });
    } catch (error: any) {
      setMessage({ type: "error", text: error.message });
    } finally { setBusy(false); }
  };

  const uploadPolicy = async (policyType: PolicyType, file: File) => {
    setBusy(true); setMessage(null);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("policy_type", policyType);
      const data = await request("/api/documents", { method: "POST", body: form });
      setDocuments(current => [data, ...current.filter(item => item.id !== data.id)]);
      setSelectedDocuments(current => ({ ...current, [policyType]: String(data.id) }));
      setMessage({ type: "success", text: file.name + " uploaded and assigned to the selected policy category." });
    } catch (error: any) {
      setMessage({ type: "error", text: error.message });
    } finally { setBusy(false); }
  };

  const initializePayment = async () => {
    if (!selectedPackage) {
      setMessage({ type: "error", text: "No assessment package is configured." }); return;
    }
    setBusy(true); setMessage(null);
    try {
      const data = await request("/api/payments/initialize", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ package_code: selectedPackage }),
      });
      if (!data.authorization_url) throw new Error("The payment provider did not return a checkout URL.");
      window.location.assign(data.authorization_url);
    } catch (error: any) {
      setMessage({ type: "error", text: error.message });
      setBusy(false);
    }
  };

  const runAssessment = async () => {
    if (!paymentId) {
      setMessage({ type: "error", text: "Complete and verify payment before starting the assessment." }); return;
    }
    setBusy(true); setMessage(null);
    try {
      const data = await request("/api/assessments", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ payment_id: paymentId, documents: selectedDocuments }),
      });
      setAssessment(data.assessment);
      setPaymentId(null);
      setMessage({ type: "success", text: "Assessment completed. Your report and findings are available below." });
      await refreshWorkspace();
    } catch (error: any) {
      setMessage({ type: "error", text: error.message });
    } finally { setBusy(false); }
  };

  if (isAdmin) return <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">Platform administrator accounts cannot purchase organisation assessments. Sign in with an organisation member account.</div>;
  if (loading) return <div className="rounded-2xl bg-white border border-slate-200 p-8 text-sm text-slate-500">Loading paid assessment workspace…</div>;

  const field = (label: string, key: keyof Organization, type = "text") => (
    <label className="block text-xs font-semibold text-slate-700">{label}
      <input type={type} value={organization[key] || ""} onChange={e => setOrganization(current => ({...current, [key]: e.target.value}))}
        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-normal" />
    </label>
  );

  return <div className="space-y-6">
    <section className="rounded-2xl border border-slate-200 bg-white p-6 space-y-4">
      <div><h2 className="text-lg font-bold text-slate-900">Organisation profile</h2><p className="text-xs text-slate-500 mt-1">Provide the organisation details used to contextualise the assessment and policy drafts.</p></div>
      <form onSubmit={saveOrganization} className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {field("Legal name *", "legal_name")}
        {field("Registration number", "registration_number")}
        {field("Industry / sector", "industry")}
        {field("Website", "website", "url")}
        {field("Country", "country")}
        {field("State", "state")}
        {field("Contact email", "contact_email", "email")}
        {field("Contact phone", "contact_phone", "tel")}
        <label className="md:col-span-2 block text-xs font-semibold text-slate-700">Registered / operating address
          <textarea value={organization.address || ""} onChange={e => setOrganization(current => ({...current, address: e.target.value}))} rows={2} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-normal" />
        </label>
        <label className="md:col-span-2 block text-xs font-semibold text-slate-700">Processing activities and personal data handled
          <textarea value={organization.processing_activities || ""} onChange={e => setOrganization(current => ({...current, processing_activities: e.target.value}))} rows={4} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-normal" placeholder="Describe the personal data collected, purposes, data subjects, systems, recipients and retention practices." />
        </label>
        <div className="md:col-span-2"><button disabled={busy || !organization.legal_name.trim()} className="rounded-lg bg-slate-900 px-4 py-2.5 text-xs font-bold text-white disabled:opacity-50">{busy ? "Saving…" : "Save organisation profile"}</button></div>
      </form>
    </section>

    <section className="rounded-2xl border border-slate-200 bg-white p-6 space-y-4">
      <div><h2 className="text-lg font-bold text-slate-900">Policy evidence</h2><p className="text-xs text-slate-500 mt-1">Upload each policy separately. If a policy does not exist, leave its selection as “No existing policy”; the assessment will score that policy as zero rather than blocking you.</p></div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {POLICY_TYPES.map(policy => <div key={policy.key} className="rounded-xl border border-slate-200 p-4 space-y-3">
          <h3 className="text-sm font-bold text-slate-800">{policy.label}</h3>
          <select value={selectedDocuments[policy.key]} onChange={e => setSelectedDocuments(current => ({...current, [policy.key]: e.target.value}))} className="w-full rounded-lg border border-slate-300 p-2 text-xs">
            <option value="">No existing policy</option>
            {documents.filter(doc => doc.policy_type === policy.key).map(doc => <option key={doc.id} value={doc.id}>{doc.filename}</option>)}
          </select>
          <label className="block text-xs font-semibold text-slate-600">Upload a policy document
            <input type="file" accept=".pdf,.docx,.xlsx,.xls,.csv" disabled={busy} onChange={e => { const file = e.target.files?.[0]; if (file) void uploadPolicy(policy.key, file); e.currentTarget.value = ""; }} className="mt-2 block w-full text-xs" />
          </label>
        </div>)}
      </div>
    </section>

    <section className="rounded-2xl border border-slate-200 bg-white p-6 space-y-4">
      <div><h2 className="text-lg font-bold text-slate-900">Assessment payment</h2><p className="text-xs text-slate-500 mt-1">Select an administrator-configured package. The server controls the amount and currency; payment is confirmed directly with Paystack.</p></div>
      {packages.length ? <>
        <select value={selectedPackage} onChange={e => setSelectedPackage(e.target.value)} className="w-full rounded-lg border border-slate-300 p-3 text-sm">
          {packages.map(item => <option key={item.package_code} value={item.package_code}>{item.description || item.package_code} — {new Intl.NumberFormat(undefined, {style: "currency", currency: item.currency}).format(item.amount_minor / 100)}</option>)}
        </select>
        <button onClick={initializePayment} disabled={busy || !organization.legal_name.trim()} className="rounded-lg bg-emerald-600 px-5 py-3 text-xs font-bold text-white disabled:opacity-50">{busy ? "Please wait…" : "Pay securely with Paystack"}</button>
      </> : <p className="rounded-lg bg-amber-50 p-3 text-xs text-amber-800">No assessment packages are configured yet. Contact the platform administrator.</p>}
      {paymentId && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 space-y-2"><p className="text-sm font-bold text-emerald-900">Payment verified</p><p className="text-xs text-emerald-800">Your verified payment is ready to be applied to one assessment.</p><button onClick={runAssessment} disabled={busy} className="rounded-lg bg-emerald-700 px-4 py-2.5 text-xs font-bold text-white disabled:opacity-50">{busy ? "Running assessment…" : "Run paid assessment"}</button></div>}
    </section>

    {message && <div className={`rounded-xl p-4 text-xs ${message.type === "error" ? "bg-red-50 text-red-800 border border-red-200" : message.type === "success" ? "bg-emerald-50 text-emerald-800 border border-emerald-200" : "bg-sky-50 text-sky-800 border border-sky-200"}`}>{message.text}</div>}

    {assessment && <section className="rounded-2xl border border-slate-200 bg-white p-6 space-y-4">
      <h2 className="text-lg font-bold text-slate-900">Assessment report #{assessment.id}</h2>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="rounded-xl bg-slate-50 p-4"><p className="text-xs text-slate-500">Overall score</p><p className="text-2xl font-extrabold">{assessment.overall_score}%</p></div>
        <div className="rounded-xl bg-slate-50 p-4"><p className="text-xs text-slate-500">External policy</p><p className="text-2xl font-extrabold">{assessment.external_policy_score}%</p></div>
        <div className="rounded-xl bg-slate-50 p-4"><p className="text-xs text-slate-500">Internal policy</p><p className="text-2xl font-extrabold">{assessment.internal_policy_score}%</p></div>
      </div>
      <p className="text-sm font-semibold">Risk classification: <span className="uppercase">{assessment.risk_level}</span></p>
      {assessment.policy_evidence?.map(item => <div key={item.policy_type} className="border-t border-slate-100 pt-3"><h3 className="text-sm font-bold">{item.policy_type === "external_privacy_policy" ? "External Privacy Policy" : "Internal Data Protection Policy"} — {item.score}% {item.is_missing ? "(missing or blank)" : ""}</h3><ul className="mt-2 space-y-2">{item.findings?.map((finding, index) => <li key={index} className="rounded-lg bg-slate-50 p-3 text-xs"><strong>{finding.title}</strong><p className="mt-1 text-slate-600">{finding.gap || finding.reason || finding.requirement}</p><p className="mt-1 text-slate-700">Corrective action: {finding.corrective_action}</p></li>)}</ul></div>)}
      <p className="text-[11px] text-slate-500">This is a platform assessment, not NDPC accreditation or legal advice.</p>
    </section>}

    {history.length > 0 && <section className="rounded-2xl border border-slate-200 bg-white p-6"><h2 className="text-sm font-bold mb-3">Assessment history</h2><div className="space-y-2">{history.map(item => <div key={item.id} className="flex justify-between border-b border-slate-100 py-2 text-xs"><span>Assessment #{item.id} · {item.created_at ? new Date(item.created_at).toLocaleString() : "Date unavailable"}</span><strong>{item.overall_score ?? "—"}% · {item.risk_level || "Pending"}</strong></div>)}</div></section>}
  </div>;
}
