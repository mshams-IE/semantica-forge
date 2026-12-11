# User guide (phases 1–3)

**Executive overview:** the semantic estate at a glance, computed live: data sources,
published models, datasets, approved metrics and joins, semantic coverage (the share of
fields with business descriptions), governed queries, recent activity and governance
exceptions. Select a layer in *From physical data to business knowledge* to see what it does.

**Data sources:** connections with their engine and caller-identity mode, the Helios data
sources that use them, a schema browser (databases → tables → columns) and demo packs.
Schema browsing needs the modeler or reviewer role.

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
