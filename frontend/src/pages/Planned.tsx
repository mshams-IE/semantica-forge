import { CalendarClock } from "lucide-react";
import type { ModuleDef } from "../lib/modules";
import { PageHead } from "../components/ui";

/** A module whose delivery phase has not shipped yet. It says so plainly instead of
 *  showing simulated screens or placeholder buttons. */
export default function Planned({ module }: { module: ModuleDef }) {
  const Icon = module.icon;
  return (
    <div className="page">
      <PageHead eyebrow={module.group} title={module.label} />
      <div className="card state">
        <div className="icon"><Icon size={22} /></div>
        <h3>Planned for phase {module.phase}{module.optional ? " (optional module)" : ""}</h3>
        <p>{module.summary}</p>
        <span className="badge"><CalendarClock size={13} aria-hidden /> Not available in this build</span>
      </div>
    </div>
  );
}
