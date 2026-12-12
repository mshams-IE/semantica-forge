// Guided demo scripts. Each step can move to a page, spotlight an element, run a live action, and
// carry presenter talking points. Targets are CSS selectors tried in order; if none is on screen
// the step is shown centred, so a tour never gets stuck on a missing element.

export type TourAction =
  | { kind: "install-demo"; label: string }
  | { kind: "go"; label: string; to: string };

export interface TourStep {
  id: string;
  chapter: string;
  title: string;
  body: string;                 // what the person reads on screen
  notes?: string[];             // presenter talking points
  route?: string;               // page to open for this step
  target?: string[];            // what to spotlight
  action?: TourAction;          // a live action the step can run
  after?: string[];             // spotlight this once the action's result appears
  requires?: "admin" | "reviewer";
}

export interface Tour {
  id: string;
  title: string;
  minutes: number;
  audience: string;
  summary: string;
  steps: TourStep[];
}


export const TOURS: Tour[] = [
  {
    id: "quick",
    title: "Quick tour",
    minutes: 3,
    audience: "First-time users",
    summary: "Where everything is and what each part is for, with one live question at the end.",
    steps: [
      { id: "q-welcome", chapter: "Welcome", title: "Welcome to Semantic Forge",
        body: "Semantic Forge turns raw lakehouse tables into governed business knowledge that people and AI agents can trust. This tour shows where everything is in about three minutes. Use → and ← (or the buttons) to move, Esc to leave.",
        notes: ["One app, packaged as a Cloudera AMP. Helios is embedded as a library, so there are no extra servers.", "Everything you see runs on live state: nothing is mocked."] },
      { id: "q-demo-data", chapter: "Welcome", title: "Demo data", route: "/sources", target: ['[data-tour="demo-packs"]', ".page-head"],
        body: "The tour uses the Refinery Intelligence demo pack: synthetic SAP maintenance and PI System sensor data, with a curated semantic model, an ontology and documents. If it is not installed yet, install it here. It takes a few seconds.",
        action: { kind: "install-demo", label: "Install the demo data" } },
      { id: "q-nav", chapter: "Find your way", title: "The workflow, top to bottom", target: [".sidebar"],
        body: "The menu follows the lifecycle: Build (connect sources, discover semantics, explore relationships, review), Deliver (data products, the model registry, Ask, documents) and Activate and govern (agents, governance, admin)." },
      { id: "q-overview", chapter: "Find your way", title: "Executive overview", route: "/", target: [".arch", ".page-head"],
        body: "The living architecture shows your estate as it is right now: sources, published models, data products, agents and checks. Every number comes from the registry, the database and the audit trail." },
      { id: "q-sources", chapter: "Find your way", title: "Data sources and connections", route: "/sources", target: [".conn-map", ".page-head"],
        body: "The connection map shows Impala, Atlas, the LLM endpoint and the registry, and whether each one tested healthy. Admins configure and test them under Admin and settings. No command line is needed." },
      { id: "q-ask", chapter: "Get answers", title: "Ask in business terms", route: "/ask", target: [".ask-box"],
        body: "Ask a question in plain words. Answers use only approved metrics and joins: Helios writes the SQL, and it runs as you. Try it.",
        action: { kind: "go", label: "Ask: open work order count by equipment type", to: "/ask?q=open%20work%20order%20count%20by%20equipment%20type" },
        after: [".answer .answer-text", ".answer"] },
      { id: "q-evidence", chapter: "Get answers", title: "Every answer shows its evidence", route: "/ask", target: [".answer .why-strip", ".answer", ".ask-box"],
        body: "Open Why trust this to see the definitions used, the physical tables, the join path, the model revision and the identity it ran as. Show the SQL reveals exactly what ran. If part of a question can't be applied, the answer says so; if none of it can, you get a refusal, not a guess." },
      { id: "q-products", chapter: "Go further", title: "Data products", route: "/products", target: [".page-head"],
        body: "Package approved semantics as owned, versioned data products with ODCS contracts, quality rules and a lifecycle from draft to published." },
      { id: "q-agents", chapter: "Go further", title: "AI agents, safely", route: "/agents", target: [".seg.big", ".page-head"],
        body: "Agents connect over an authenticated MCP endpoint with personal, scoped tokens. They get the same governed answers people do, and always act as the person who owns the token." },
      { id: "q-gov", chapter: "Go further", title: "Trust, measured", route: "/governance", target: [".gauges", ".page-head"],
        body: "Governance scores answers against reference SQL and checks schema drift and data quality. It also keeps every trace and approval. That's how you show the semantics deserve trust." },
      { id: "q-end", chapter: "Done", title: "You're ready",
        body: "That's the tour. For the full story, pick the Refinery reliability demo from the Guided demo button in the top bar. It walks through discovery to agents, with talking points for presenting." },
    ],
  },
  {
    id: "story",
    title: "Refinery reliability: the full demo",
    minutes: 12,
    audience: "Presenting to customers or executives",
    summary: "From raw SAP and PI tables to trusted answers, documents, agents and governance, with talking points for each step.",
    steps: [
      { id: "s-open", chapter: "1 · The problem", title: "Raw tables don't answer business questions",
        body: "A refinery has SAP maintenance orders, an equipment master, PI System sensor readings and engineering limits, spread over cryptic tables (AUFNR, EQUNR, TPLNR). Which pumps are running hot? Which units have overdue work? Today that takes a specialist and a lot of SQL.",
        notes: ["Ask the audience how long it takes them today to get a trusted answer to 'which pumps are running hot against their approved limit?'", "The real issue is not SQL. It's agreeing on what the tables mean, and proving the answer is right.", "Semantic Forge captures that meaning once, gets it approved, and serves it to people and agents."] },
      { id: "s-data", chapter: "1 · The problem", title: "Our demo estate", route: "/sources", target: ['[data-tour="demo-packs"]', ".page-head"],
        body: "We use synthetic data shaped like real SAP PM and PI System exports. It includes four pumps with a drifting bearing temperature and two orphaned historian elements, so there is something real to find.",
        action: { kind: "install-demo", label: "Install the demo data" },
        notes: ["All synthetic, generated locally. Works fully air-gapped.", "The same flow runs on Impala in CDW: the engine changes, the experience doesn't."] },
      { id: "s-connect", chapter: "2 · Connect", title: "Connected, as the user", route: "/sources", target: [".conn-map", ".page-head"],
        body: "Each connection is configured and tested in the app. Queries to Impala run as the signed-in user through impersonation, verified with EFFECTIVE_USER(), so Ranger policies apply to every answer.",
        notes: ["No service account answering for everyone: if Ranger hides a column from you, Semantic Forge can't show it either.", "Secrets are encrypted and never reach the browser."] },
      { id: "s-discover", chapter: "3 · Discover", title: "AI semantic discovery", route: "/discovery", target: [".page-head"],
        body: "Discovery harvests table metadata, profiles the data, and verifies candidate joins on the actual values. An LLM then proposes business names, descriptions and metrics, with the evidence attached to each proposal.",
        notes: ["The LLM proposes, the data verifies, a person approves. Nothing is published on the model's word.", "Works without an LLM too: profiling and verified joins still run."] },
      { id: "s-explore", chapter: "3 · Discover", title: "Relationships, proven on the data", route: "/explorer?model=refinery", target: [".react-flow", ".page-head"],
        body: "Each edge is a join verified on the data, with its match ratio and cardinality. That's how the SAP equipment number links PI historian elements to maintenance orders, even though no foreign key says so.",
        notes: ["Point at the SAP ↔ PI link: that's the integration nobody documented.", "Switch to the Constellation layout for the wow moment."] },
      { id: "s-review", chapter: "4 · Approve", title: "Human review, with evidence", route: "/review", target: [".page-head"],
        body: "Reviewers accept, edit or reject each proposal. Business metrics and sensitive fields need explicit approval, optimistic locking prevents silent overwrites, and every decision is audited.",
        notes: ["Separation of duties can require that the author is not the publisher."] },
      { id: "s-registry", chapter: "4 · Approve", title: "Published, versioned, portable", route: "/registry", target: [".timeline", ".page-head"],
        body: "Approved semantics are published as Apache Ossie models: open, portable, and content-addressed. Every revision is kept, can be compared with the others, and can be rolled back.",
        notes: ["Ossie is an open format: no lock-in to Semantic Forge."] },
      { id: "s-ontology", chapter: "5 · Meaning", title: "The business vocabulary", route: "/ontology", target: [".onto-orbit", ".page-head"],
        body: "The ontology names the business concepts (equipment, work orders, sensor readings, operating limits) and maps them onto the model's datasets. Hover a class to see how it connects.",
        notes: ["Parsed by Helios's own ontology parser: what you see is what the engine reads.", "This is the vocabulary agents and documents share."] },
      { id: "s-ask", chapter: "6 · Answers", title: "Ask a business question", route: "/ask", target: [".ask-box"],
        body: "Now the payoff: a question in business words, answered from approved metrics only.",
        action: { kind: "go", label: "Ask: overdue work order count by production unit name", to: "/ask?q=overdue%20work%20order%20count%20by%20production%20unit%20name" },
        after: [".answer .answer-text", ".answer"],
        notes: ["Let the chart animate, then scroll to the evidence.", "Helios compiled the SQL deterministically. No LLM wrote it."] },
      { id: "s-proof", chapter: "6 · Answers", title: "Show your work", route: "/ask", target: [".answer .why-strip", ".answer"],
        body: "Why trust this opens the definitions, tables, join path, revision and identity. Show the SQL reveals exactly what ran, sorted and limited in the database. Package as data product turns this answer into a governed product in one click.",
        notes: ["This is the difference from chat-over-SQL tools: the answer carries its own proof.", "Ask \u201cWhich pumps had bearing temperature readings above their approved high limit in the last 7 days?\u201d: no LLM, yet it reads pumps, bearing temperature and the 7-day window from the approved model and the data."] },
      { id: "s-refuse", chapter: "6 · Answers", title: "It refuses instead of guessing", route: "/ask", target: [".ask-box"],
        body: "Ask something the approved semantics can't answer.",
        action: { kind: "go", label: "Ask: what is the weather in Dubai tomorrow?", to: "/ask?q=What%20is%20the%20weather%20in%20Dubai%20tomorrow%3F" },
        after: [".answer.refused", ".answer"],
        notes: ["A refusal is a feature: no hallucinated SQL, no confident wrong number.", "The refusal suggests the closest approved metrics, and a modeler can add what's missing."] },
      { id: "s-docs", chapter: "7 · Documents", title: "Documents linked to the data", route: "/documents", target: [".ask-box"],
        body: "Search inspection reports and manuals. Equipment numbers, tags and model numbers in the text are verified against the warehouse as you: green chips are verified, amber chips aren't.",
        action: { kind: "go", label: "Search: bearing temperature inspection", to: "/documents?q=bearing%20temperature%20inspection" },
        after: [".link-graph", ".doc-hit"],
        notes: ["Point at the linked-records graph: documents on the left, real equipment on the right.", "Search 'P-999Z spare' to show an unverified identifier: a tag that doesn't exist in the data."] },
      { id: "s-products", chapter: "8 · Deliver", title: "Data products with contracts", route: "/products", target: [".page-head"],
        body: "Teams package semantics as data products: an owner, a purpose, an ODCS v3 contract, quality rules and a lifecycle. Publishing pins a model revision, so consumers never see a moving target.",
        notes: ["The contract is generated and validated against the official ODCS schema."] },
      { id: "s-agents", chapter: "9 · Agents", title: "Agents on governed ground", route: "/agents", target: [".seg.big", ".page-head"],
        body: "Any MCP client (Claude, Cursor, Cloudera Agent Studio) can connect with a scoped personal token. Agents discover data products and ask questions, and they get the same governed, audited answers, as the token's owner.",
        notes: ["Open the Tester tab and run ask_question to show exactly what an agent receives.", "Monitoring shows live traffic through the gateway, including denials."] },
      { id: "s-gov", chapter: "10 · Trust", title: "Prove it", route: "/governance", target: [".gauges", ".page-head"],
        body: "Governance runs reference questions and scores grounded answers against the reference SQL. With an LLM configured, it also scores a text-to-SQL baseline for comparison. Add schema drift, quality rules, traces and the approval trail, and trust becomes measurable.",
        notes: ["Run an evaluation live from the Evaluations tab: it takes seconds on the demo data.", "Grounded vs. baseline is the slide your CDO wants."], requires: "reviewer" },
      { id: "s-close", chapter: "Close", title: "From raw tables to trusted knowledge",
        body: "Discover, understand, connect, govern, activate. All in one AMP on Cloudera, air-gapped if you need it, with every answer explainable and every query run as the person asking.",
        notes: ["Next step suggestion: run discovery on 10–20 of the customer's own tables in a workshop.", "Leave time for questions; the Quick tour is a good hand-out for new users."] },
    ],
  },
];
