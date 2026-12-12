import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info, Plus, Trash2 } from "lucide-react";
import { api, type AuditEntry, type ConfigView } from "../lib/api";
import { SettingsSection } from "../components/SettingsSection";
import { Empty, ErrorState, Loading, PageHead, StatusBadge, timeAgo } from "../components/ui";

const TABS = ["Configuration", "Roles", "Audit trail", "Diagnostics"] as const;

export default function Admin() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Configuration");
  return (
    <div className="page">
      <PageHead eyebrow="Admin and settings" title="Configuration center">
        Configure, test and operate the embedded Helios without editing files or running commands. Values the platform
        manages are shown locked, with their source.
      </PageHead>
      <div className="tabs" role="tablist">
        {TABS.map((t) => <button key={t} role="tab" className="tab" aria-selected={tab === t} onClick={() => setTab(t)}>{t}</button>)}
      </div>
      {tab === "Configuration" && <ConfigTab />}
      {tab === "Roles" && <RolesTab />}
      {tab === "Audit trail" && <AuditTab />}
      {tab === "Diagnostics" && <DiagnosticsTab />}
    </div>
  );
}

function ConfigTab() {
  const q = useQuery({ queryKey: ["config"], queryFn: () => api.get<ConfigView>("/api/admin/config") });
  const [section, setSection] = useState("llm");
  if (q.isLoading) return <Loading lines={8} />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const v = q.data!;
  return (
    <div className="stack">
      <div className="notice info"><Info size={16} aria-hidden />
        <div>Precedence, highest first: <b>{v.precedence.join(" → ")}</b>.
          {v.profile && <> Helios settings profile: <code>{v.profile}</code>.</>}
          {v.secret_key_source === "generated-demo-key" && <> Secrets are encrypted with a generated demo key; set <code>SF_SECRET_KEY</code> for real deployments.</>}
        </div>
      </div>
      {v.runtime?.error && <div className="notice fail" role="alert"><b>Helios could not use the current configuration:</b>&nbsp;{v.runtime.error}</div>}
      <div className="tabs" role="tablist" aria-label="Configuration sections">
        {v.sections.map((s) => <button key={s.id} role="tab" className="tab" aria-selected={section === s.id} onClick={() => setSection(s.id)}>{s.label}</button>)}
      </div>
      <SettingsSection key={section} view={v} section={section} />
    </div>
  );
}

interface RoleRow { username: string; role: string; granted_by: string; granted_at: string | null; managed: boolean; }

function RolesTab() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["roles"], queryFn: () => api.get<RoleRow[]>("/api/admin/roles") });
  const [username, setUsername] = useState("");
  const [role, setRole] = useState("modeler");
  const grant = useMutation({ mutationFn: () => api.post<RoleRow[]>("/api/admin/roles", { username, role }), onSuccess: (d) => { qc.setQueryData(["roles"], d); setUsername(""); } });
  const revoke = useMutation({ mutationFn: (r: RoleRow) => api.del<RoleRow[]>(`/api/admin/roles/${encodeURIComponent(r.username)}/${r.role}`), onSuccess: (d) => qc.setQueryData(["roles"], d) });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  return (
    <div className="stack">
      <div className="card stack">
        <h2>Grant a role</h2>
        <p className="muted">Roles decide what someone can do in Semantic Forge. What data they can see is decided by the warehouse (Ranger) for the user each query runs as.</p>
        <form className="row wrap" onSubmit={(e) => { e.preventDefault(); grant.mutate(); }}>
          <div className="field" style={{ minWidth: 240 }}><label htmlFor="g-user">User name</label><input id="g-user" className="input" value={username} onChange={(e) => setUsername(e.target.value)} required /></div>
          <div className="field"><label htmlFor="g-role">Role</label>
            <select id="g-role" className="input" value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="admin">Administrator</option><option value="modeler">Semantic modeler</option><option value="reviewer">Reviewer</option><option value="consumer">Consumer</option><option value="presenter">Demo presenter (opens the Demo workspace)</option>
            </select></div>
          <button className="btn primary" style={{ alignSelf: "flex-end" }} disabled={!username || grant.isPending}><Plus size={16} /> Grant</button>
        </form>
        {grant.error && <div className="notice fail">{(grant.error as Error).message}</div>}
      </div>
      <div className="card flush"><div className="table-wrap"><table className="data">
        <thead><tr><th>User</th><th>Role</th><th>Granted by</th><th>When</th><th /></tr></thead>
        <tbody>{q.data!.map((r) => (
          <tr key={`${r.username}-${r.role}-${r.managed}`}><td>{r.username}</td><td><span className="badge accent">{r.role}</span></td>
            <td>{r.granted_by}</td><td className="faint">{r.granted_at ? timeAgo(r.granted_at) : "deployment"}</td>
            <td>{!r.managed && <button className="btn sm ghost danger" onClick={() => revoke.mutate(r)} aria-label={`Revoke ${r.role} from ${r.username}`}><Trash2 size={14} /></button>}</td></tr>))}
        </tbody></table></div></div>
    </div>
  );
}

function AuditTab() {
  const [filter, setFilter] = useState("");
  const q = useQuery({ queryKey: ["audit", filter], queryFn: () => api.get<AuditEntry[]>(`/api/admin/audit?limit=300${filter ? `&action=${encodeURIComponent(filter)}` : ""}`) });
  return (
    <div className="stack">
      <div className="row wrap">
        <div className="field" style={{ minWidth: 280 }}><label htmlFor="a-filter">Action starts with</label>
          <input id="a-filter" className="input" placeholder="config. · helios. · roles. · access." value={filter} onChange={(e) => setFilter(e.target.value)} /></div>
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorState error={q.error} /> : q.data!.length === 0 ? <Empty title="No audit events match" /> : (
        <div className="card flush"><div className="table-wrap"><table className="data">
          <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Target</th><th>Outcome</th><th>Details</th></tr></thead>
          <tbody>{q.data!.map((e) => (
            <tr key={e.id}><td className="faint" style={{ whiteSpace: "nowrap" }}>{new Date(e.at).toLocaleString()}</td><td>{e.actor}</td>
              <td className="mono" style={{ fontSize: 12 }}>{e.action}</td><td>{e.target ?? "—"}</td>
              <td><StatusBadge status={e.outcome === "ok" ? "ok" : e.outcome === "denied" ? "warning" : "failed"}>{e.outcome}</StatusBadge></td>
              <td className="mono faint" style={{ fontSize: 11, maxWidth: 420, wordBreak: "break-word" }}>{Object.keys(e.details ?? {}).length ? JSON.stringify(e.details) : ""}</td></tr>))}
          </tbody></table></div></div>
      )}
    </div>
  );
}

function DiagnosticsTab() {
  const q = useQuery({ queryKey: ["diag"], queryFn: () => api.get<Record<string, unknown>>("/api/admin/diagnostics") });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  return <div className="card"><pre className="mono" style={{ margin: 0, whiteSpace: "pre-wrap", fontSize: 12 }}>{JSON.stringify(q.data, null, 2)}</pre></div>;
}
