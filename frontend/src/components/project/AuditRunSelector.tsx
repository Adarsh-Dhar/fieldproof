import { useSelection } from "../../api/selection";
import Select from "../ui/Select";

/** Audit-run picker for the active project. Pages that need a run read
 *  the same selection state, so switching here updates the whole
 *  workspace. */
export default function AuditRunSelector() {
  const { runId, runs, chooseRun, loadError } = useSelection();
  return (
    <div className="run-selector">
      {loadError && <span className="error">{loadError}</span>}
      <label className="run-selector-label">
        Audit run
        <Select value={runId} onChange={(e) => chooseRun(e.target.value)}
                disabled={!runs.length} aria-label="Select audit run">
          <option value="">— choose —</option>
          {runs.map((r) => (
            <option key={r.api_run_id} value={r.api_run_id}>
              {r.run_id || r.api_run_id}
              {r.run_id && r.run_id !== r.api_run_id ? ` (job ${r.api_run_id})` : ""}
              {" — "}{r.status}
            </option>
          ))}
        </Select>
      </label>
    </div>
  );
}
