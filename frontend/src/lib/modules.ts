import {
  Activity, Bot, Boxes, Database, FileSearch, GitBranch, Library, LayoutDashboard, MessagesSquare,
  Network, Settings, ShieldCheck, Sparkles, type LucideIcon,
} from "lucide-react";

export interface ModuleDef {
  path: string;
  label: string;
  icon: LucideIcon;
  group: "Overview" | "Build" | "Deliver" | "Activate and govern";
  phase: number;           // delivery phase in which the module becomes available
  summary: string;
  role?: "admin";
  optional?: boolean;
}

// Phases follow the delivery plan; a module appears as "planned" until its phase ships.
export const CURRENT_PHASE = 6;

export const MODULES: ModuleDef[] = [
  { path: "/", label: "Executive overview", icon: LayoutDashboard, group: "Overview", phase: 1,
    summary: "The semantic estate: sources, models, coverage, activity and exceptions, from live state." },
  { path: "/sources", label: "Data sources", icon: Database, group: "Build", phase: 1,
    summary: "Connections, Helios data sources, schema browsing and demo packs." },
  { path: "/discovery", label: "AI semantic discovery", icon: Sparkles, group: "Build", phase: 2,
    summary: "Harvest → profile → propose with Helios, as resumable background jobs with profiling limits." },
  { path: "/explorer", label: "Relationship explorer", icon: Network, group: "Build", phase: 2,
    summary: "Interactive graph of datasets, verified joins, confidence and fact/dimension roles; lasso a cluster into a product." },
  { path: "/review", label: "Review studio", icon: ShieldCheck, group: "Build", phase: 2,
    summary: "Evidence, rationale and risk for every proposal; accept, edit, reject, regenerate and publish through Helios." },
  { path: "/ontology", label: "Ontology studio", icon: GitBranch, group: "Build", phase: 6,
    summary: "Taxonomy, ontology, semantic-model mappings — a Semantic Forge LinkML extension, versioned LinkML parsed by Helios; the instance knowledge graph is roadmap." },
  { path: "/products", label: "Data product factory", icon: Boxes, group: "Deliver", phase: 3,
    summary: "Owned, versioned data products with ODCS v3 contracts, lifecycle states and a searchable catalog." },
  { path: "/registry", label: "Model registry", icon: Library, group: "Deliver", phase: 3,
    summary: "Published Apache Ossie revisions: inspect, validate, diff, roll back, import and export." },
  { path: "/ask", label: "Ask enterprise data", icon: MessagesSquare, group: "Deliver", phase: 4,
    summary: "Questions resolved against approved semantics, compiled by Helios, run as you, with the full trace." },
  { path: "/documents", label: "Document intelligence", icon: FileSearch, group: "Deliver", phase: 6, optional: true,
    summary: "Optional adapter to an enterprise document search, matched to assets by verified identifiers." },
  { path: "/agents", label: "Agents and MCP", icon: Bot, group: "Activate and govern", phase: 5,
    summary: "Authenticated remote MCP endpoint over Helios's tools, config generation and tool testing." },
  { path: "/governance", label: "Governance and trust", icon: Activity, group: "Activate and govern", phase: 7,
    summary: "Validation, drift, evaluations across revisions, grounded vs text-to-SQL comparison and audit." },
  { path: "/admin", label: "Admin and settings", icon: Settings, group: "Activate and govern", phase: 1, role: "admin",
    summary: "Configuration center, connection tests, roles, audit trail and diagnostics." },
];
