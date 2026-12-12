/** Example values for forms, taken from what the user has selected, so placeholders never suggest the wrong domain. */
const DOMAINS: [RegExp, string, string][] = [
  [/refin|maint|asset|sap|plant|equip/i, "Asset maintenance", "relate equipment to sensor readings and maintenance history"],
  [/telecom|network|cell|ran|outage/i, "Network operations", "relate cell performance to outages and customer tickets"],
  [/financ|ledger|gl_|invoice|payment/i, "Finance", "explain revenue, cost and margin by business unit"],
  [/sales|crm|customer|order/i, "Sales and customers", "relate customers to orders, revenue and churn"],
];

export const slug = (s: string, sep = "_") => s.toLowerCase().replace(/\(.*?\)/g, "").replace(/[^a-z0-9]+/g, sep).replace(new RegExp(`^${sep}+|${sep}+$`, "g"), "").slice(0, 40);
const title = (s: string) => s.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

export function hintsFor(...context: (string | undefined)[]) {
  const text = context.filter(Boolean).join(" ");
  const [, domain, objective] = DOMAINS.find(([re]) => re.test(text)) ?? [null, "e.g. Finance", "relate the main entities to the measures people ask about"];
  const base = slug(context.find(Boolean) ?? "") || "my_model";
  return { id: base, name: title(base), domain, objective: `What should people and agents be able to ask? e.g. ${objective}` };
}
