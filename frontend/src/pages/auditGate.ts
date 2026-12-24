import type { ProjectReadiness } from "../api/client";

/** Pure audit-start gating rules, shared by the UI and tests.
 *
 * The server enforces the same rules (409 READINESS_BLOCKED /
 * READINESS_ACK_REQUIRED); these helpers only drive the disabled state and
 * error messaging so the two never disagree.
 */
export function auditBlocked(readiness: ProjectReadiness | null): boolean {
  return readiness?.status === "blocked";
}

export function warningsNeedAck(readiness: ProjectReadiness | null): boolean {
  return readiness?.status === "ready_with_warnings";
}

export function startDisabled(readiness: ProjectReadiness | null,
                              ackWarnings: boolean): boolean {
  return auditBlocked(readiness) ||
         (warningsNeedAck(readiness) && !ackWarnings);
}

/** Human-readable message for a failed audit start, or "" if unrelated. */
export function startErrorMessage(code: string | undefined,
                                   readiness: ProjectReadiness | null): string {
  if (code === "READINESS_BLOCKED")
    return "The server reports technical blockers in this project's " +
           "evidence. Review the Evidence readiness page.";
  if (code === "READINESS_ACK_REQUIRED")
    return "The server requires acknowledgement of the readiness " +
           "warnings before an audit can start.";
  if (readiness?.status === "blocked")
    return "Evidence has technical blockers. Fix them on the " +
           "Evidence readiness page before starting an audit.";
  if (warningsNeedAck(readiness))
    return "Acknowledge the readiness warnings before starting the audit.";
  return "";
}
