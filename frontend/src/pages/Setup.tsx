import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Building2, CheckCircle2, FlaskConical, Info } from "lucide-react";
import { api, type ConfigView, type SetupStatus } from "../lib/api";
import { SettingsSection } from "../components/SettingsSection";
import { Denied, ErrorState, Loading, PageHead } from "../components/ui";
import { DemoPacks } from "./DataSources";

const FLOW = [
  { id: "path", label: "Choose how to start" },
  { id: "llm", label: "AI inference endpoint" },
  { id: "impala", label: "Impala" },
  { id: "atlas", label: "Atlas (optional)" },
  { id: "done", label: "Ready" },
];

export default function Setup() {
  const status = useQuery({ queryKey: ["setup"], queryFn: () => api.get<SetupStatus>("/api/setup/status") });
  const config = useQuery({ queryKey: ["config"], queryFn: () => api.get<ConfigView>("/api/admin/config"), enabled: !!status.data?.can_configure });
  const [step, setStep] = useState("path");
  const [path, setPath] = useState<"enterprise" | "demo" | null>(null);

  if (status.isLoading) return <div className="page"><Loading /></div>;
  if (status.error) return <div className="page"><ErrorState error={status.error} /></div>;
  const s = status.data!;
  if (!s.can_configure) return <div className="page"><Denied message="Setup needs the administrator role." /></div>;
  const done = (id: string) => s.steps.find((x) => x.id === id)?.done;

  return (
    <div className="page">
      <PageHead eyebrow="First launch" title="Set up Semantic Forge">
        Deploy → configure → test → discover → review → publish → activate agents. No files to edit and nothing else to install.
      </PageHead>
      {s.workbench_detected && <div className="notice info"><Info size={16} aria-hidden />Cloudera AI Workbench detected{ s.profile ? ` (Helios profile ${s.profile})` : ""}: values from project environment variables are filled in and locked.</div>}
      {s.helios_error && <div className="notice fail" role="alert">{s.helios_error}</div>}
      <div className="wizard">
        <nav className="steps" aria-label="Setup steps">
          {FLOW.filter((f) => path !== "demo" || ["path", "llm", "done"].includes(f.id)).map((f, i) => (
            <button key={f.id} className={`step${done(f.id) || (f.id === "path" && path) ? " done" : ""}`} aria-current={step === f.id ? "step" : undefined} onClick={() => setStep(f.id)}>
              <span className="num">{done(f.id) ? <CheckCircle2 size={14} /> : i + 1}</span>{f.label}
            </button>
          ))}
        </nav>
        <div className="stack">
          {step === "path" && (
            <div className="grid two">
              <button className="choice" onClick={() => { setPath("enterprise"); setStep("llm"); }}>
                <Building2 size={22} aria-hidden style={{ color: "var(--accent-text)" }} />
                <h3>Connect my Cloudera environment</h3>
                <span className="muted">Impala over Iceberg, Atlas glossary, and your Cloudera AI Inference endpoint. Queries run as each user.</span>
              </button>
              <button className="choice" onClick={() => { setPath("demo"); setStep("llm"); }}>
                <FlaskConical size={22} aria-hidden style={{ color: "var(--accent-text)" }} />
                <h3>Explore with a demo pack</h3>
                <span className="muted">Synthetic refinery data in DuckDB, a curated model and reference questions. No credentials needed; an LLM is optional.</span>
              </button>
            </div>
          )}
          {["llm", "impala", "atlas"].includes(step) && (config.isLoading ? <Loading /> : config.error ? <ErrorState error={config.error} /> :
            <>
              {step === "llm" && path === "demo" && <div className="notice"><Info size={16} aria-hidden />Optional in demo mode: published models and governed queries work without an LLM. Discovery proposals need one.</div>}
              <SettingsSection key={step} view={config.data!} section={step} />
              <div className="row"><div className="spacer" />
                <button className="btn" onClick={() => setStep(path === "demo" ? "done" : step === "llm" ? "impala" : step === "impala" ? "atlas" : "done")}>Continue</button></div>
            </>)}
          {step === "done" && (
            <div className="stack">
              {path === "demo" && <DemoPacks />}
              <div className="card stack">
                <h2>Next steps</h2>
                <p className="muted">Browse your schemas in Data sources, then start AI semantic discovery (phase 2) on a business domain. The executive overview reflects everything you publish.</p>
                <div className="row"><Link className="btn primary" to="/">Go to the overview</Link><Link className="btn" to="/sources">Data sources</Link></div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
