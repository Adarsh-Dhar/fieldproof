import { useEffect, useState } from "react";
import { api, type CompareData, type RunComparison } from "../api/client";
import { useSelection } from "../api/selection";
import {
  hasComparison, isEmptyComparison, summarize,
} from "../api/compareUtils";
import AuditOverview from "../components/compare/AuditOverview";
import SummaryCounters from "../components/compare/SummaryCounters";
import FindingDiffList from "../components/compare/FindingDiffList";
import FileChangeTable from "../components/compare/FileChangeTable";
import VerdictChangeTable from "../components/compare/VerdictChangeTable";
import RemediationTable from "../components/compare/RemediationTable";
import ReviewPanel from "../components/compare/ReviewPanel";

export default function Compare() {
  const { runId, Selectors } = useSelection();
  const [data, setData] = useState<CompareData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setData(null); setError("");
    if (!runId) return;
    setLoading(true);
    api.compare(runId)
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [runId]);

  const cmp = (hasComparison(data) ? data!.comparison : null) as
    RunComparison | null;
  const summary = summarize(cmp);

  return (
    <section>
      <h1>Run comparison</h1>
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {loading && <p><span className="spinner" />Comparing runs…</p>}
      {error && <p className="error">Could not load comparison: {error}</p>}

      {runId && data && !loading && !data.has_comparison && (
        <div className="card">
          <p>This is the first decided audit for the project — there is no
            previous approved run to compare against.</p>
          <p className="hint">Run a re-audit after correcting evidence to
            produce a comparison.</p>
        </div>
      )}

      {data && cmp && (
        <>
          <AuditOverview baseline={cmp.baseline} project={data.project} />
          <SummaryCounters summary={summary} />

          {isEmptyComparison(cmp) ? (
            <div className="card">
              <h2>No differences</h2>
              <p className="hint">The current audit produced no findings,
                verdict changes or evidence changes relative to the baseline
                approved run.</p>
            </div>
          ) : (
            <>
              <FindingDiffList diffs={cmp.finding_diffs ?? []}
                workbenchRun={cmp.baseline?.current?.api_run_id} />
              <FileChangeTable
                files={cmp.changed_file_details ?? cmp.changed_files.map(
                  (f) => ({ filename: f, change_type: "modified",
                            previous_sha256: null, current_sha256: null,
                            previous_bytes: null, current_bytes: null }))} />
              <VerdictChangeTable changes={cmp.verdict_changes ?? []} />
              <RemediationTable outcomes={cmp.action_outcomes ?? []}
                                diffs={cmp.finding_diffs} />
              <ReviewPanel cmp={cmp} />
            </>
          )}
        </>
      )}

    </section>
  );
}
