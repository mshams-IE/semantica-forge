import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, KeyRound, Play, Plug, ShieldBan, Wrench } from "lucide-react";
import { api, type AgentToken, type AgentTool, type AuditItem, type ModelSummary } from "../lib/api";
import { AgentTraffic } from "../components/AgentTraffic";
import { CodeView } from "../components/CodeView";
import { Empty, Kpi, Loading, PageHead, timeAgo, useToast } from "../components/ui";

type Tab = "connect" | "tokens" | "tools" | "tester" | "activity";

function CopyBtn({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return <button type="button" className="btn sm ghost" onClick={() => { navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); }); }}>
    {done ? <Check size={14} /> : <Copy size={14} />} {done ? "Copied" : label}</button>;
}

function snippets(url: string, token: string) {
  return {
    "Claude Code": `claude mcp add --transport http semantic-forge ${url} \\\n  --header "Authorization: Bearer ${token}"`,
    "Cursor / VS Code (mcp.json)": JSON.stringify({ mcpServers: { "semantic-forge": { url, headers: { Authorization: `Bearer ${token}` } } } }, null, 2),
    "Python (MCP SDK)": `import asyncio\nfrom mcp import ClientSession\nfrom mcp.client.streamable_http import create_mcp_http_client, streamable_http_client\n\nasync def main():\n    http = create_mcp_http_client(headers={"Authorization": "Bearer ${token}"})\n    async with http, streamable_http_client("${url}", http_client=http) as (read, write, *_):\n        async with ClientSession(read, write) as s:\n            await s.initialize()\n            r = await s.call_tool("ask_question", {"question": "open work order count by equipment type"})\n            print(r.content[0].text)\n\nasyncio.run(main())`,
    "Cloudera Agent Studio / any HTTP client": `POST ${url}\nAuthorization: Bearer ${token}\nContent-Type: application/json\nAccept: application/json, text/event-stream\n\n{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_data_products","arguments":{}}}`,
  };
}

function Connect({ fresh }: { fresh: string | null }) {
  const ep = useQuery({ queryKey: ["agents-endpoint"], queryFn: () => api.get<{ url: string; enabled: boolean; auth_mode: string; mode: string }>("/api/agents/endpoint") });
  const [which, setWhich] = useState("Claude Code");
  if (!ep.data) return <Loading />;
  const snip = snippets(ep.data.url, fresh ?? "<YOUR_AGENT_TOKEN>");
  return (
    <div className="stack">
      <div className="card row wrap" style={{ gap: 16 }}>
        <Plug size={20} aria-hidden style={{ color: "var(--accent-text)" }} />
        <div className="spacer"><div className="faint" style={{ fontSize: 12 }}>MCP endpoint (Streamable HTTP)</div><div className="mono" style={{ fontSize: 14 }}>{ep.data.url}</div></div>
        <CopyBtn text={ep.data.url} label="Copy URL" />
        <span className={`badge ${ep.data.enabled ? "ok" : "warn"}`}>{ep.data.enabled ? "enabled" : "disabled by policy"}</span>
      </div>
      <div className="notice info" style={{ fontSize: 13 }}>
        Every call needs an agent token (or a verified JWT in JWT mode). The agent acts as the token's owner. It can't name
        another user, and it gets no shared service identity. {fresh ? "The snippets below contain your new token: copy them now, it won't be shown again." : "Create a token on the Tokens tab to fill it into these snippets."}
        {" "}Behind Cloudera AI Workbench, external agents must also reach the application URL through the Workbench proxy. Check how your Workbench authenticates programmatic application access.
      </div>
      <div className="seg" role="tablist">{Object.keys(snip).map((k) => <button key={k} role="tab" aria-selected={which === k} className={which === k ? "on" : ""} onClick={() => setWhich(k)}>{k}</button>)}</div>
      <div style={{ position: "relative" }}>
        <div style={{ position: "absolute", right: 8, top: 8, zIndex: 1 }}><CopyBtn text={snip[which as keyof typeof snip]} /></div>
        <CodeView text={snip[which as keyof typeof snip]} lang="json" maxHeight={360} />
      </div>
    </div>
  );
}

function Tokens({ onFresh }: { onFresh: (t: string) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const tokens = useQuery({ queryKey: ["agent-tokens"], queryFn: () => api.get<AgentToken[]>("/api/agents/tokens") });
  const tools = useQuery({ queryKey: ["agent-tools"], queryFn: () => api.get<{ tools: AgentTool[]; policy: Record<string, unknown> }>("/api/agents/tools") });
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelSummary[]>("/api/models") });
  const [name, setName] = useState("");
  const [days, setDays] = useState(30);
  const [selTools, setSelTools] = useState<string[]>([]);
  const [selModels, setSelModels] = useState<string[]>([]);
  const [created, setCreated] = useState<AgentToken | null>(null);
  const [confirm, setConfirm] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => api.post<AgentToken>("/api/agents/tokens", { name, days, tools: selTools.length ? selTools : null, models: selModels.length ? selModels : null }),
    onSuccess: (t) => { setCreated(t); onFresh(t.token!); setName(""); qc.invalidateQueries({ queryKey: ["agent-tokens"] }); },
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api.post(`/api/agents/tokens/${id}/revoke`),
    onSuccess: () => { setConfirm(null); toast("Token revoked: agents using it are refused from now on"); qc.invalidateQueries({ queryKey: ["agent-tokens"] }); },
  });
  const maxDays = Number(tools.data?.policy.token_max_days ?? 90);
  const toggle = (arr: string[], set: (v: string[]) => void, v: string) => set(arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);
  return (
    <div className="stack">
      <form className="card stack tight" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
        <b>New agent token</b>
        <div className="row wrap" style={{ gap: 12 }}>
          <label className="field" style={{ flex: 2, minWidth: 220 }}><span>Name</span><input className="input" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. maintenance copilot" /></label>
          <label className="field" style={{ width: 160 }}><span>Lifetime (days, max {maxDays})</span><input className="input" type="number" min={1} max={maxDays} value={days} onChange={(e) => setDays(Number(e.target.value))} /></label>
        </div>
        <div className="faint" style={{ fontSize: 12 }}>Restrict to tools (none selected = every tool the policy allows)</div>
        <div className="row wrap" style={{ gap: 6 }}>{tools.data?.tools.filter((t) => t.enabled).map((t) => <button type="button" key={t.name} className={`chip-btn ${selTools.includes(t.name) ? "on" : ""}`} aria-pressed={selTools.includes(t.name)} onClick={() => toggle(selTools, setSelTools, t.name)}>{t.name}</button>)}</div>
        <div className="faint" style={{ fontSize: 12 }}>Restrict to models (none selected = all published models)</div>
        <div className="row wrap" style={{ gap: 6 }}>{models.data?.filter((m) => m.status === "published").map((m) => <button type="button" key={m.id} className={`chip-btn ${selModels.includes(m.id) ? "on" : ""}`} aria-pressed={selModels.includes(m.id)} onClick={() => toggle(selModels, setSelModels, m.id)}>{m.name}</button>)}</div>
        <div className="row"><button className="btn primary" disabled={!name.trim() || create.isPending}><KeyRound size={15} /> Create token</button>
          {create.error && <span className="fail-text" style={{ fontSize: 13 }}>{(create.error as Error).message}</span>}</div>
      </form>
      {created?.token && (
        <div className="card token-reveal" role="alert">
          <b>Copy your token now. It is shown only once.</b>
          <div className="row" style={{ gap: 8 }}><code className="mono token-secret">{created.token}</code><CopyBtn text={created.token} /></div>
          <span className="faint" style={{ fontSize: 12 }}>Semantic Forge keeps only a SHA-256 hash. If you lose it, revoke it and create a new one. The Connect tab now shows ready-to-paste snippets.</span>
        </div>)}
      {tokens.isLoading ? <Loading /> : !tokens.data?.length ? <Empty title="No agent tokens yet" icon={<KeyRound size={22} />}>Create one above to connect an agent.</Empty> : (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>Name</th><th>Token</th><th>Scope</th><th>State</th><th>Expires</th><th>Last used</th><th className="num">Calls</th><th /></tr></thead>
          <tbody>{tokens.data.map((t) => (
            <tr key={t.id}>
              <td><b>{t.name}</b></td><td className="mono faint">{t.hint}</td>
              <td style={{ fontSize: 12 }}>{t.tools ? `${t.tools.length} tool(s)` : "all tools"} · {t.models ? t.models.join(", ") : "all models"}</td>
              <td><span className={`badge ${t.state === "active" ? "ok" : t.state === "revoked" ? "fail" : "warn"}`}>{t.state}</span></td>
              <td className="faint">{new Date(t.expires_at).toLocaleDateString()}</td><td className="faint">{t.last_used_at ? timeAgo(t.last_used_at) : "never"}</td>
              <td className="num mono">{t.use_count}</td>
              <td>{t.state === "active" && (confirm === t.id
                ? <span className="row" style={{ gap: 4 }}><button className="btn sm danger" onClick={() => revoke.mutate(t.id)}>Revoke now</button><button className="btn sm ghost" onClick={() => setConfirm(null)}>Keep</button></span>
                : <button className="btn sm ghost" onClick={() => setConfirm(t.id)}><ShieldBan size={14} /> Revoke</button>)}</td>
            </tr>))}</tbody>
        </table></div>)}
    </div>
  );
}

function Tools() {
  const tools = useQuery({ queryKey: ["agent-tools"], queryFn: () => api.get<{ tools: AgentTool[]; policy: Record<string, unknown> }>("/api/agents/tools") });
  if (!tools.data) return <Loading />;
  return (
    <div className="tool-grid">{tools.data.tools.map((t, i) => (
      <div key={t.name} className={`card tool-card ${t.enabled ? "" : "off"}`} style={{ animationDelay: `${i * 40}ms` }}>
        <div className="row" style={{ gap: 8 }}><Wrench size={15} aria-hidden /><b className="mono">{t.name}</b><span className="spacer" />
          <span className={`badge ${t.effect === "read" ? "info" : "accent"}`}>{t.effect === "read" ? "metadata" : "runs SQL as caller"}</span></div>
        <p className="muted" style={{ fontSize: 13 }}>{t.description}</p>
        <div className="row wrap" style={{ gap: 4 }}>{Object.entries(t.input_schema.properties ?? {}).map(([k, v]) =>
          <span key={k} className="badge mono" title={v.description}>{k}{t.input_schema.required?.includes(k) ? "*" : ""}: {v.type ?? "any"}</span>)}</div>
        <div className="faint" style={{ fontSize: 11.5 }}>{t.source === "helios" ? "Helios semantic tool" : "Semantic Forge governed tool"}{t.enabled ? "" : " · disabled by governance policy"}</div>
      </div>))}</div>
  );
}

const EXAMPLES: Record<string, object> = {
  ask_question: { question: "open work order count by equipment type" }, list_models: {}, list_data_products: {},
  search_semantics: { question: "bearing temperature" }, describe_model: { model: "refinery" },
  compile_query: { metrics: ["open_work_order_count"], dimensions: ["refinery.sap_equi.EQART"], model: "refinery" },
  run_query: { metrics: ["open_work_order_count"], dimensions: ["refinery.sap_equi.EQART"], model: "refinery", limit: 20 },
};

function Tester() {
  const tools = useQuery({ queryKey: ["agent-tools"], queryFn: () => api.get<{ tools: AgentTool[] }>("/api/agents/tools") });
  const [tool, setTool] = useState("ask_question");
  const [args, setArgs] = useState(JSON.stringify(EXAMPLES.ask_question, null, 2));
  const [parseErr, setParseErr] = useState<string | null>(null);
  const run = useMutation({ mutationFn: (a: object) => api.post<{ ok: boolean; result: unknown }>("/api/agents/try", { tool, arguments: a }) });
  return (
    <div className="tester">
      <form className="card stack tight" onSubmit={(e) => { e.preventDefault(); try { const a = JSON.parse(args || "{}"); setParseErr(null); run.mutate(a); } catch { setParseErr("Arguments must be a JSON object"); } }}>
        <label className="field"><span>Tool</span>
          <select className="input" value={tool} onChange={(e) => { setTool(e.target.value); setArgs(JSON.stringify(EXAMPLES[e.target.value] ?? {}, null, 2)); }}>
            {tools.data?.tools.filter((t) => t.enabled).map((t) => <option key={t.name} value={t.name}>{t.name}</option>)}</select></label>
        <label className="field"><span>Arguments (JSON)</span><textarea className="input mono" rows={9} value={args} onChange={(e) => setArgs(e.target.value)} spellCheck={false} /></label>
        {parseErr && <span className="fail-text" style={{ fontSize: 13 }}>{parseErr}</span>}
        <button className="btn primary" disabled={run.isPending}><Play size={15} /> {run.isPending ? "Running…" : "Run as me"}</button>
        <span className="faint" style={{ fontSize: 12 }}>Runs through the same governed dispatcher agents use, as you, and is audited with channel "tester".</span>
      </form>
      <div className="card stack tight" style={{ minWidth: 0 }}>
        <div className="row"><b>Result</b>{run.data && <span className={`badge ${run.data.ok ? "ok" : "fail"}`}>{run.data.ok ? "ok" : "error"}</span>}</div>
        {run.data ? <CodeView text={JSON.stringify(run.data.result, null, 2)} lang="json" maxHeight={460} /> : <span className="faint">Run a tool to see exactly what an agent receives.</span>}
      </div>
    </div>
  );
}

function ActivityView() {
  const act = useQuery({ queryKey: ["agent-activity"], queryFn: () => api.get<AuditItem[]>("/api/agents/activity?limit=300"), refetchInterval: 5000 });
  const stats = useMemo(() => {
    const calls = (act.data ?? []).filter((a) => a.action.startsWith("mcp.call."));
    const by = new Map<string, { ok: number; bad: number }>();
    for (const c of calls) { const k = c.action.slice(9); const v = by.get(k) ?? { ok: 0, bad: 0 }; if (c.outcome === "ok") v.ok++; else v.bad++; by.set(k, v); }
    return { calls, by: [...by.entries()].sort((a, b) => b[1].ok + b[1].bad - a[1].ok - a[1].bad), denied: calls.filter((c) => c.outcome === "denied").length,
      sessions: (act.data ?? []).filter((a) => a.action === "mcp.session").length, authFail: (act.data ?? []).filter((a) => a.action === "mcp.auth").length };
  }, [act.data]);
  if (!act.data) return <Loading />;
  const max = Math.max(1, ...stats.by.map(([, v]) => v.ok + v.bad));
  return (
    <div className="stack">
      <div className="grid kpis"><Kpi label="Tool calls" value={stats.calls.length} /><Kpi label="Denied by policy" value={stats.denied} /><Kpi label="Sessions" value={stats.sessions} /><Kpi label="Rejected authentications" value={stats.authFail} /></div>
      <div className="card"><AgentTraffic events={act.data} /></div>
      <div className="two-col">
        <div className="card stack tight"><b>Calls by tool</b>
          {stats.by.length ? stats.by.map(([k, v]) => (
            <div key={k} className="bar-row"><span className="mono" style={{ width: 170, fontSize: 12.5 }}>{k}</span>
              <div className="bar-track"><div className="bar-fill" style={{ width: `${(v.ok / max) * 100}%` }} /><div className="bar-fill bad" style={{ width: `${(v.bad / max) * 100}%` }} /></div>
              <span className="mono faint" style={{ width: 52, textAlign: "right", fontSize: 12 }}>{v.ok + v.bad}</span></div>)) : <span className="faint">No calls yet.</span>}
        </div>
        <div className="card stack tight" style={{ maxHeight: 360, overflowY: "auto" }}><b>Recent</b>
          {act.data.slice(0, 40).map((a) => (
            <div key={a.id} className="hist" style={{ cursor: "default" }}>
              <span className={`dot ${a.outcome === "ok" ? "answered" : a.outcome === "denied" ? "denied" : "error"}`} />
              <span className="spacer"><span className="mono" style={{ fontSize: 12 }}>{a.action.replace("mcp.call.", "")}</span> <span className="faint" style={{ fontSize: 12 }}>{a.actor}{a.details?.channel ? ` · ${a.details.channel}` : ""}{a.details?.reason ? ` · ${a.details.reason}` : ""}</span></span>
              <span className="faint" style={{ fontSize: 11 }}>{timeAgo(a.at)}</span></div>))}
        </div>
      </div>
    </div>
  );
}

export default function Agents() {
  const [tab, setTab] = useState<Tab>("connect");
  const [fresh, setFresh] = useState<string | null>(null);
  const tabs: [Tab, string][] = [["connect", "Connect"], ["tokens", "Tokens"], ["tools", "Tool catalog"], ["tester", "Tester"], ["activity", "Monitoring"]];
  return (
    <div className="page wide">
      <PageHead eyebrow="Agents and MCP" title="Agent integration center">
        A remote, authenticated MCP endpoint over approved semantics. Agents discover governed metrics and data products, ask
        questions and run Helios-compiled queries. Every call runs as a real person, is checked against role, token scope and policy,
        and is audited.
      </PageHead>
      <div className="seg big" role="tablist" aria-label="Agent integration sections">
        {tabs.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      {tab === "connect" && <Connect fresh={fresh} />}
      {tab === "tokens" && <Tokens onFresh={(t) => setFresh(t)} />}
      {tab === "tools" && <Tools />}
      {tab === "tester" && <Tester />}
      {tab === "activity" && <ActivityView />}
    </div>
  );
}
