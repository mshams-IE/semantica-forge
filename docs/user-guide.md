# User guide

> **New here?** Click **Guided demo** in the top bar. The *Quick tour* (3 minutes) shows where everything is and asks a live
> question. *Refinery reliability: the full demo* (12 minutes) tells the whole story from raw tables to agents and governance.
> Choose **I'm presenting** for talking points and a timer. Move with the arrow keys or a presentation clicker, press **N** to show or hide the
> notes, and **Esc** to leave. First-time visitors are offered the quick tour automatically.
>
> The app opens in the light (day) theme. Use the sun/moon button to switch; your choice is remembered. (phases 1–3)

**Live and Demo.** The switch in the top bar moves between two workspaces instantly, with nothing to restart.
**Live** is your real estate: connections, models, products and agents. **Demo** holds the synthetic demo packs and shows an
orange banner on every page, so demo numbers are never mistaken for real ones. Nothing in Demo reaches Live, and the
reverse. The guided tours run in Demo and switch there for you. Who can open Demo is set by an administrator (by default:
administrators and people with the Demo presenter role); inside Demo, anyone allowed in can run the whole story, from
discovery to approval, on the synthetic data. If another browser tab switches workspace, this one follows and tells you.

**Executive overview:** the semantic estate at a glance, computed live: data sources,
published models, datasets, approved metrics and joins, semantic coverage (the share of
fields with business descriptions), governed queries, recent activity and governance
exceptions. Select a layer in *From physical data to business knowledge* to see what it does.

**Data sources:** connections with their engine and caller-identity mode, the Helios data
sources that use them, a schema browser (databases → tables → columns) and demo packs.
Schema browsing needs the modeler or reviewer role.

**Demo packs** (in the Demo workspace) open with content in every module: two data products per pack (one published with a contract,
quality rules and a pinned model revision; one waiting in review), a second model revision so the registry's
diff and rollback have history, and a reference evaluation, a schema-drift scan and quality checks already run.
The approvals are made by two labelled demo users, `demo-modeler` and `demo-reviewer`, so separation of duties is
visible in the approval trail.

**Semantic coverage** means the same everywhere: the share of fields that carry an approved business description.
Ontology mapping is reported separately, per model, on Governance and trust.

**Modules marked "planned"** open a page that says which phase delivers them. They do not
show simulated screens.

Keyboard: the first Tab on any page focuses **Skip to content**. All controls are reachable
by keyboard and show a visible focus ring. Switch between light and dark themes from the top bar.

## AI semantic discovery

Choose a data source, a database and the tables, then name the model and describe the
business domain and the objective. The objective guides the AI. Warehouse metadata never
gives it instructions. Runs move through **harvest → profile → propose → review → publish**:

- With no LLM connected, a run stops after profiling. The joins it verified are already
  visible in the explorer. Connect an LLM and press **Resume**.
- A table above the row limit holds the run before profiling. Choose **Exclude and continue**, or
  **Allow full scan** if you accept the cost.

## Relationship explorer

Choose a published model or a discovery run. Line width shows how many values match.
Orange lines were found by the key scout, and dashed lines are suggestions awaiting
judgement. Click a join to see its overlap, orphan values and cardinality. Drag on the canvas
(or Shift-click) to select tables, then **Discover these as a model**.

## Review studio

Filter to *Needs explicit decision* first. Each proposal shows its evidence, the AI's
rationale and any risks. Modelers can edit and add notes. Reviewers accept, reject, bulk-accept
low-risk items above the threshold, and publish. If someone else changed the review, your
action is refused and the page reloads the latest version.

## Data product factory

**Catalog** lists published products: their purpose, metrics, owner, freshness and intended
consumers. **Workbench** creates new products from a published model; you can also lasso tables
in the relationship explorer and choose *Create a data product from these*.

Work through the tabs (definition, datasets and metrics, quality and rules, SLA and access) until
the readiness ring is complete, then move the product along its lifecycle. Approving, publishing and
activating need the reviewer role. Publishing pins the model revision and freezes the ODCS contract.
To change a published product, start a new version. You can compare published versions, and each
contract downloads as YAML or JSON.

## Model registry

Each model shows its revisions as a timeline, with the active one marked. Inspect any revision
as YAML or JSON, check its validation, compare it with the previous revision, or **Activate**
an earlier one to roll back. Queries and agents switch to it immediately, and the change is recorded.
**Import Ossie** publishes a model from a file after Helios validates it.

## Ask enterprise data

Open **Ask enterprise data**, type a question in business terms, and optionally scope it to one data product or model.

1. Semantic Forge searches the approved semantics of each published model (or only the product's metrics and datasets) and picks the best match.
2. A planner turns the question into metrics, dimensions, filters and a sort order. Without an LLM, the **deterministic planner** reads them from the approved model and the data: metric names, descriptions and synonyms; "by", "per", "which" and "top N"; values it finds in low-cardinality fields (“pumps” → `Equipment type = PUMP`, read as you); and time windows such as “last 7 days” or “this quarter” on the fact's time field. “Lowest” sorts ascending. With an LLM configured it can interpret freer wording. Every name the planner returns is checked against the approved model. Anything invented is refused.
3. Helios compiles the SQL, and the warehouse runs it **as you**, with the row limit and timeout from the query policy. Ranking happens in the database before the limit, so “top 5” is exactly the first five of the full ranking.
4. The answer shows a one-line reading of what was answered, the chart and rows with business labels, and **Why trust this**: the definitions used, the physical tables, the join path, the model revision and the identity it ran as. **Show the SQL** reveals every compiled statement.

**Partly answered.** If some words in the question could not be applied (a vendor the model has no field for, a time
window on a metric with no time field), the answer is marked **Partly answered**. A banner shows what was answered and
lists what was not applied, so a number is never presented as more specific than it is. **Rephrase** puts the question back
in the box.

**Package as data product.** Any answer can become a draft data product in one click. It carries the metrics, the datasets the
answer used, the filters, the question as an example, and starter quality rules (not-null on each grouping field, a minimum row
count). A product made from a partly answered question is named after what was answered and lists what was not applied under
*Limitations*. It then goes through the normal lifecycle: review, approval by someone other than its creator, publication.

If the approved semantics can't answer, you get **Not answerable from approved semantics** with the closest approved metrics. Questions that span two facts run as an explicit multi-query plan, one governed query per fact, combined on their shared dimensions. The answer labels this.

Every question is stored as a trace. You see your own; reviewers and admins see everyone's.

## Connect an agent (MCP)

Open **Agents and MCP**.

1. **Tokens.** Create a token, optionally limited to some tools and models, and copy it. It is shown only once.
2. **Connect.** Copy the snippet for Claude Code, Cursor or VS Code, the Python MCP SDK, or any HTTP client. Right after you create a token, the snippets include it.
3. **Tool catalog.** See what agents can call and which tools run SQL as the caller.
4. **Tester.** Run any tool as yourself to see exactly what an agent receives.
5. **Monitoring.** Watch live agent traffic through the gateway, calls by tool, denials and rejected authentications.

The agent always acts as you. Revoke a token at any time. Agents using it are refused from the next call.

## Ontology studio

- **Ontology map:** classes around the core, coloured by kind. A halo means the class is mapped to data. Select a class to see its attributes, links and mapping.
- **Taxonomy:** the class tree.
- **Mappings:** class → semantic-model dataset → physical table, plus relationships and glossary concepts.
- **Versions:** compare versions, publish a draft (reviewer; the author may not publish when separation of duties is on), and import a LinkML extension.
- **AI assistant:** pick a published model to get class proposals for the datasets and joins it does not map yet. Edit names, accept, and a draft is created.
- **Knowledge graph:** the instance graph is a Helios roadmap item and is not simulated here.

## Document intelligence

Search documents in business words. You only see documents your role may read. Identifiers in the text appear as chips:

- **green** means verified against warehouse data you can see, and shows which ontology class it belongs to;
- **amber** means it looks like an identifier but no matching record is visible to you (for example decommissioned equipment).

**Linked records** draws documents against the records they mention. Ask answers list related documents when answer values appear in them.

## Governance and trust

- **Trust overview:**
  - gauges for grounded accuracy, baseline accuracy, schema sync, quality and coverage;
  - coverage per model;
  - recent checks.
- **Evaluations:** run a reference suite. Each question is answered through Ask and compared with the reference SQL's result. When an LLM is configured, the LLM also writes SQL from the raw tables as a baseline. Without an LLM the baseline shows *not run*. Open **Detail** for the comparison, the trace and the baseline SQL.
- **Schema drift:** compares each dataset's fields with the live table, read as you.
  - Missing columns are breaking.
  - New columns are additions.
- **Data quality:** runs a product's contract quality rules against the warehouse.
- **Query traces / Approval trail:** every question, and every approval, publication, activation, token and access change. Export the approval trail to CSV.
- **Backup and retention (admin):** download a verified backup and apply retention.
