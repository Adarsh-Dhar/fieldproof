import type { ChangedFileDetail } from "../../api/client";
import { fileChangeType, formatBytes, shortHash } from "../../api/compareUtils";
import StatusBadge from "../StatusBadge";

/** Section D — evidence file changes with hash and size comparison. */
export default function FileChangeTable({ files }:
  { files: ChangedFileDetail[] }) {
  if (!files?.length) {
    return (
      <div className="card">
        <h2>Evidence file changes</h2>
        <p className="hint">No evidence files changed between the two
          audit snapshots.</p>
      </div>
    );
  }
  return (
    <div className="card">
      <h2>Evidence file changes <span className="hint">({files.length})</span></h2>
      <p className="hint">
        Hashes come from each run's evidence manifest. A changed file never
        resolves a finding automatically — it forces human review.
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr><th>File</th><th>Change</th><th>Previous SHA-256</th>
              <th>Current SHA-256</th><th>Previous size</th>
              <th>Current size</th></tr>
          </thead>
          <tbody>
            {files.map((f) => (
              <tr key={f.filename}>
                <td><code>{f.filename}</code></td>
                <td><StatusBadge value={fileChangeType(f)} /></td>
                <td className="sha"><code>{shortHash(f.previous_sha256)}</code></td>
                <td className="sha"><code>{shortHash(f.current_sha256)}</code></td>
                <td>{formatBytes(f.previous_bytes)}</td>
                <td>{formatBytes(f.current_bytes)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
