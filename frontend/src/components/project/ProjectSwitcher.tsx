import { useNavigate, useLocation } from "react-router-dom";
import { useSelection } from "../../api/selection";
import Select from "../ui/Select";

/** Jump between projects while staying in the same workspace section.
 *  All run- and finding-scoped query state belongs to the old project, so
 *  it is stripped — the new project's own runs are validated and selected
 *  by ProjectLayout once they load. */
export default function ProjectSwitcher() {
  const { projects, project } = useSelection();
  const nav = useNavigate();
  const loc = useLocation();
  if (projects.length < 2) return null;

  return (
    <Select
      className="project-switcher"
      value={project}
      aria-label="Switch project"
      onChange={(e) => {
        const id = e.target.value;
        // Keep the current section/sub-section when switching projects.
        const m = loc.pathname.match(/^(\/projects\/[^/]+)(\/.*)?$/);
        const rest = m?.[2] ?? "";
        const next = new URLSearchParams(loc.search);
        for (const k of ["run", "finding", "severity", "verdict",
                         "tracking"])
          next.delete(k);
        const qs = next.toString();
        nav(`/projects/${encodeURIComponent(id)}${rest}${qs ? `?${qs}` : ""}`);
      }}>
      {projects.map((p) => <option key={p} value={p}>{p}</option>)}
    </Select>
  );
}
