import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Lock, PlugZap, RotateCcw, Save } from "lucide-react";
import { api, ApiError, type CheckResult, type ConfigField, type ConfigView } from "../lib/api";
import { ChecksList, StatusBadge, useToast } from "./ui";

const TESTABLE = new Set(["llm", "impala", "atlas", "storage"]);

function sourceLabel(f: ConfigField) {
  if (f.locked) return f.source;
  return f.source === "ui" ? "set here" : "default";
}

/** One configuration section: fields rendered from the server's specs, locked when the
 *  environment manages them, secrets write-only, with an optional live connection test. */
export function SettingsSection({ view, section, onSaved }: { view: ConfigView; section: string; onSaved?: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const fields = useMemo(() => view.fields.filter((f) => f.section === section), [view, section]);
  const meta = view.sections.find((s) => s.id === section)!;
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [test, setTest] = useState<CheckResult | null>(null);
  const dirty = Object.keys(values).length > 0 || Object.keys(secrets).length > 0;

  const current = (f: ConfigField) => (f.key in values ? values[f.key] : f.value);
  const set = (k: string, v: unknown) => setValues((s) => ({ ...s, [k]: v }));
  const payload = () => ({ values, secrets });

  const save = useMutation({
    mutationFn: () => api.put<ConfigView>("/api/admin/config", payload()),
    onSuccess: (res) => {
      setValues({}); setSecrets({});
      qc.setQueryData(["config"], res);
      qc.invalidateQueries({ queryKey: ["setup"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
      toast(res.restart_required?.length ? "Saved. Some changes apply after a restart." : "Saved and applied.");
      onSaved?.();
    },
  });
  const runTest = useMutation({
    mutationFn: () => api.post<CheckResult>(`/api/admin/config/test/${section}`, payload()),
    onSuccess: setTest,
  });

  return (
    <section className="card stack" aria-labelledby={`sec-${section}`}>
      <div>
        <h2 id={`sec-${section}`}>{meta.label}</h2>
        <p className="muted" style={{ marginTop: 4 }}>{meta.description}</p>
      </div>
      <div className="form-grid">
        {fields.map((f) => {
          const id = `f-${f.key}`;
          const lockedTitle = f.locked ? `Managed by the ${f.source}; change it there.` : undefined;
          return (
            <div className="field" key={f.key}>
              <label htmlFor={id}>
                {f.label}
                {f.locked && <span className="badge info" title={lockedTitle}><Lock size={11} aria-hidden /> {sourceLabel(f)}</span>}
                {!f.locked && f.source === "ui" && <span className="badge">{sourceLabel(f)}</span>}
                {f.restart && <span className="badge warn" title="Applies after a controlled restart">restart</span>}
              </label>
              {f.kind === "secret" ? (
                <div className="row" style={{ gap: 8 }}>
                  <input id={id} className="input" type="password" autoComplete="new-password" disabled={f.locked || !view.secrets_available}
                    placeholder={f.set ? `●●●●●●●● (set${f.fingerprint ? `, ${f.fingerprint}` : ""}) — type to replace` : f.locked ? "set in the environment" : "not set"}
                    value={secrets[f.key] ?? ""} onChange={(e) => setSecrets((s) => ({ ...s, [f.key]: e.target.value }))} />
                  {f.set && !f.locked && <button type="button" className="btn sm ghost" onClick={() => setSecrets((s) => ({ ...s, [f.key]: "" }))} title="Clear this secret">Clear</button>}
                </div>
              ) : f.kind === "enum" ? (
                <select id={id} className="input" disabled={f.locked} value={String(current(f) ?? "")} onChange={(e) => set(f.key, e.target.value || null)}>
                  <option value="">— not set —</option>
                  {f.options.filter(Boolean).map((o) => <option key={o} value={o}>{o}</option>)}
                </select>
              ) : f.kind === "bool" ? (
                <label className="check"><input id={id} type="checkbox" disabled={f.locked} checked={Boolean(current(f))} onChange={(e) => set(f.key, e.target.checked)} /> Enabled</label>
              ) : f.kind === "list" ? (
                <input id={id} className="input" disabled={f.locked} value={Array.isArray(current(f)) ? (current(f) as string[]).join(", ") : String(current(f) ?? "")}
                  onChange={(e) => set(f.key, e.target.value.split(",").map((x) => x.trim()).filter(Boolean))} />
              ) : (
                <input id={id} className="input" disabled={f.locked} type={f.kind === "int" || f.kind === "float" ? "number" : f.kind === "url" ? "url" : "text"}
                  step={f.kind === "float" ? "any" : undefined} min={f.min ?? undefined} max={f.max ?? undefined}
                  placeholder={f.placeholder} value={current(f) == null ? "" : String(current(f))}
                  onChange={(e) => set(f.key, e.target.value === "" ? null : e.target.value)} />
              )}
              {f.help && <span className="help">{f.help}</span>}
            </div>
          );
        })}
      </div>
      {!view.secrets_available && fields.some((f) => f.kind === "secret") && (
        <div className="notice warn"><KeyRound size={16} aria-hidden /> Secret storage is off until an administrator sets SF_SECRET_KEY on the project.</div>
      )}
      {save.error && <div className="notice fail" role="alert">{save.error instanceof ApiError ? save.error.message : String(save.error)}</div>}
      <div className="row wrap">
        <button className="btn primary" disabled={!dirty || save.isPending} onClick={() => save.mutate()}><Save size={16} /> {save.isPending ? "Saving…" : "Save and apply"}</button>
        {dirty && <button className="btn ghost" onClick={() => { setValues({}); setSecrets({}); }}><RotateCcw size={16} /> Discard</button>}
        <div className="spacer" />
        {TESTABLE.has(section) && (
          <button className="btn" disabled={runTest.isPending} onClick={() => runTest.mutate()}>
            <PlugZap size={16} /> {runTest.isPending ? "Testing…" : dirty ? "Test unsaved values" : "Test connection"}
          </button>
        )}
      </div>
      {runTest.error && <div className="notice fail" role="alert">{String((runTest.error as Error).message)}</div>}
      {test && (
        <div className="stack tight" aria-live="polite">
          <div className="row"><b>Result</b> <StatusBadge status={test.status} /></div>
          <ChecksList checks={test.checks} />
        </div>
      )}
    </section>
  );
}
