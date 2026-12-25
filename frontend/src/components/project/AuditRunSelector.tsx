import { useNavigate, useSearchParams } from "react-router-dom";
import { useSelection } from "../../api/selection";
import Select from "../ui/Select";

/** Audit-run picker for the active project. Choosing a run rewrites the
 *  ?run= query param (replace navigation) — ProjectLayout turns that
 *  param into the shared selection, so context and URL never diverge.
 *  Run-scoped filters from the previous audit are cleared with it. */
export default function AuditRunSelector() {
  const { runId, runs, runsLoaded, loadError } = useSelection();
  const nav = useNavigate();
  const [searchParams] = useSearchParams();

  function onChange(value: string) {
    const next = new URLSearchParams(searchParams);
    next.set("run", value);
    // Stale per-finding / per-run filters must not leak into the new run.
    for (const k of ["finding", "severity", "verdict", "tracking"])
      next.delete(k);
    nav(`?${next.toString()}`, { replace: true });
  }

  return (
    <div className="run-selector">
      {loadError && <span className="error">{loadError}</span>}
      <label className="run-selector-label">
        Audit run
        <Select value={runId} onChange={(e) => onChange(e.target.value)}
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
      {runsLoaded && !runs.length && !loadError && (
        <span className="hint">No audit runs yet — upload evidence, then
          run the first audit.</span>
      )}
    </div>
  );
}
