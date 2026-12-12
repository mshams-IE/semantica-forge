import { useEffect } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Radio } from "lucide-react";
import { api, setShownWorkspace, WORKSPACE_EVENT, type WorkspaceInfo } from "../lib/api";
import { useToast } from "./ui";

export function useWorkspace() {
  return useQuery({ queryKey: ["workspace"], queryFn: () => api.get<WorkspaceInfo>("/api/workspace"), staleTime: 60_000 });
}

/** Switch workspaces in place: nothing restarts. Every cached answer is dropped so no screen mixes the two. */
export function useSwitchWorkspace() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const loc = useLocation();
  return useMutation({
    mutationFn: (name: "live" | "demo") => api.post<WorkspaceInfo>("/api/workspace", { name }),
    onSuccess: async (info) => {
      setShownWorkspace(info.current);
      const top = "/" + (loc.pathname.split("/")[1] ?? "");        // a product or run page may not exist in the other workspace
      if (top !== loc.pathname) nav(top === "/" ? "/" : top);
      qc.setQueryData(["workspace"], info);
      await qc.resetQueries({ predicate: (q) => q.queryKey[0] !== "workspace" });
    },
  });
}

/** Keeps the page honest when another tab switches workspace. */
export function useWorkspaceGuard() {
  const qc = useQueryClient();
  const ws = useWorkspace();
  const toast = useToast();
  useEffect(() => { if (ws.data) setShownWorkspace(ws.data.current); }, [ws.data]);
  useEffect(() => {
    const on = (e: Event) => {
      const name = (e as CustomEvent<string>).detail;
      toast(`Another tab switched to ${name === "demo" ? "the Demo workspace" : "Live"}; this page now shows the same.`);
      qc.resetQueries();
    };
    window.addEventListener(WORKSPACE_EVENT, on);
    return () => window.removeEventListener(WORKSPACE_EVENT, on);
  }, [qc, toast]);
}

export function WorkspaceSwitch() {
  const ws = useWorkspace();
  const sw = useSwitchWorkspace();
  if (!ws.data || ws.data.available.length < 2) return null;
  const cur = ws.data.current;
  return (
    <div className={`ws-switch ${cur}`} role="radiogroup" aria-label="Workspace">
      {(["live", "demo"] as const).map((n) => (
        <button key={n} role="radio" aria-checked={cur === n} className={cur === n ? "on" : ""} disabled={sw.isPending}
          onClick={() => cur !== n && sw.mutate(n)}
          title={n === "live" ? "Your real connections, models, products and agents" : "Synthetic demo packs, kept apart from Live"}>
          {n === "live" ? <Radio size={14} aria-hidden /> : <FlaskConical size={14} aria-hidden />}
          <span>{n === "live" ? "Live" : "Demo"}</span>
        </button>))}
    </div>
  );
}

export function DemoBanner() {
  const ws = useWorkspace();
  const sw = useSwitchWorkspace();
  if (ws.data?.current !== "demo") return null;
  return (
    <div className="demo-banner" role="note">
      <FlaskConical size={16} aria-hidden />
      <span><b>Demo workspace.</b> Synthetic data from the demo packs. Nothing here reaches your live connections, products or agents.</span>
      <span className="spacer" />
      {ws.data.available.includes("live") && <button className="btn sm" onClick={() => sw.mutate("live")}>Back to Live</button>}
    </div>
  );
}
