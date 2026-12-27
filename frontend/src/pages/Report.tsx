import { useEffect, useState } from "react";
import { api } from "../api/client";
import { useSelection } from "../api/selection";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";
import { useAuth } from "../context/AuthContext";

/** Minimal markdown renderer: headings, lists, bold, code, quotes, tables-as-text. */
function md(src: string): string {
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
  const inline = (s: string) => esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  const out: string[] = [];
  let inList = false, inQuote = false, inCode = false;
  const close = () => {
    if (inList) { out.push("</ul>"); inList = false; }
    if (inQuote) { out.push("</blockquote>"); inQuote = false; }
    if (inCode) { out.push("</code></pre>"); inCode = false; }
  };
  for (const line of src.split("\n")) {
    if (line.startsWith("```")) {
      if (inCode) { out.push("</code></pre>"); inCode = false; }
      else { close(); out.push("<pre><code>"); inCode = true; }
      continue;
    }
    if (inCode) { out.push(inline(line)); continue; }
    let m;
    if ((m = line.match(/^(#{1,4})\s+(.*)/))) {
      close(); const lv = m[1].length;
      out.push(`<h${lv}>${inline(m[2])}</h${lv}>`); continue;
    }
    if (line.startsWith("> ")) {
      if (!inQuote) { if (inList) { out.push("</ul>"); inList = false; } out.push("<blockquote>"); inQuote = true; }
      out.push(`<p>${inline(line.slice(2))}</p>`); continue;
    }
    if (inQuote) { out.push("</blockquote>"); inQuote = false; }
    if ((m = line.match(/^[-*]\s+(.*)/))) {
      if (!inList) { out.push("<ul>"); inList = true; }
      out.push(`<li>${inline(m[1])}</li>`); continue;
    }
    if (inList) { out.push("</ul>"); inList = false; }
    if (!line.trim()) { out.push(""); continue; }
    out.push(`<p>${inline(line)}</p>`);
  }
  close();
  return out.join("\n");
}

export default function Report() {
  const { runId, project, chooseRun, Selectors, runs } = useSelection();
  const { can } = useAuth();
  const [mdText, setMdText] = useState("");
  const [err, setErr] = useState("");
  const [raw, setRaw] = useState(false);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfErr, setPdfErr] = useState("");
  const [zipBusy, setZipBusy] = useState(false);
  const [zipErr, setZipErr] = useState("");
  const [preciseLoc, setPreciseLoc] = useState(false);

  useEffect(() => {
    setMdText(""); setErr(""); setPdfErr(""); setPdfBusy(false);
    setZipErr(""); setZipBusy(false);
    setPreciseLoc(false);
    if (runId) api.report(runId).then(setMdText)
      .catch((e) => setErr(e?.message ?? String(e)));
  }, [runId]);

  const statusLine = mdText.match(/\*\*Status:\*\*\s*(.+)/)?.[1]?.trim() ?? "";
  const isDraft = /DRAFT/i.test(statusLine);
  const isRejected = /REJECTED/i.test(statusLine);

  const downloadPdf = async () => {
    if (!runId || pdfBusy) return;
    setPdfBusy(true); setPdfErr("");
    try {
      const blob = await api.reportPdf(runId, preciseLoc);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `fieldproof-${runId}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setPdfErr(e?.message ?? String(e));
    } finally {
      setPdfBusy(false);
    }
  };

  const downloadEvidenceZip = async () => {
    if (!runId || zipBusy) return;
    setZipBusy(true); setZipErr("");
    try {
      const blob = await api.evidenceZip(runId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `fieldproof-evidence-${runId}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setZipErr(e?.message ?? String(e));
    } finally {
      setZipBusy(false);
    }
  };

  return (
    <section>
      <PageHeader title="Audit report" />
      <Selectors />
      {runId && (
        <Card title="Report">
          <div className="row">
            <strong>Audit status</strong>
            <span className={isRejected ? "error" : isDraft ? "warn" : ""}>
              {statusLine || "…"}</span>
          </div>
          <div className="row">
            {can("reports.export") && <>
              <button onClick={downloadPdf} disabled={pdfBusy}>
                {pdfBusy ? "Generating PDF…" : "Download professional PDF"}
              </button>
              <button onClick={() => {
                const blob = new Blob([mdText], { type: "text/markdown" });
                const a = document.createElement("a");
                a.href = URL.createObjectURL(blob);
                a.download = `fieldproof-${runId}.md`;
                a.click();
                URL.revokeObjectURL(a.href);
              }}>Export Markdown</button>
            </>}
            {can("evidence.precise_locations") && <button
              onClick={downloadEvidenceZip} disabled={zipBusy}>
              {zipBusy ? "Preparing archive…" : "Download evidence appendix (.zip)"}
            </button>}
            <label className="inline">
              <input type="checkbox" checked={raw}
                onChange={(e) => setRaw(e.target.checked)} /> raw source
            </label>
          </div>
          {can("evidence.precise_locations") && <div className="row">
            <label className="inline">
              <input type="checkbox" checked={preciseLoc}
                onChange={(e) => setPreciseLoc(e.target.checked)} />
              {" "}Include precise observation locations
            </label>
            <span className="hint">
              Precise locations are excluded by default. Enabling this embeds
              exact observation coordinates in the downloaded PDF.
            </span>
          </div>}
          {pdfErr && <p className="error">{pdfErr}</p>}
          {zipErr && <p className="error">{zipErr}</p>}
          <p className="hint">
            The evidence appendix is a ZIP of the original files exactly as
            they were ingested for this audit — it can contain precise
            ecological locations or personal information. Handle it with the
            same care as the source evidence.
          </p>
          {err && <p className="error">{err}</p>}
          {mdText && (raw
            ? <pre className="report">{mdText}</pre>
            : <div className="report" dangerouslySetInnerHTML={{ __html: md(mdText) }} />)}
          {!mdText && !err && <p>Loading…</p>}
        </Card>
      )}
      {project && runs.length > 1 && (
        <p className="hint">Re-audit comparison (section 12) appears when this
          run follows a previously decided run of <code>{project}</code>.</p>
      )}
    </section>
  );
}
