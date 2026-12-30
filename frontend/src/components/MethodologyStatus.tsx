import { useEffect, useState } from "react";
import { api, type MethodologyStatus } from "../api/client";

/** Persistent assessment-methodology status: scope, rulebook verification
 *  state and the professional limitation. Rendered on the overview and
 *  project pages so the product is never read as a certified assessment. */
export default function MethodologyStatus({ moduleId }: { moduleId?: string }) {
  const [m, setM] = useState<MethodologyStatus | null>(null);
  useEffect(() => {
    api.methodology(moduleId).then(setM).catch(() => setM(null));
  }, [moduleId]);
  if (!m) return null;
  const guidanceBits = [
    m.guidance.document && `${m.guidance.document}, ${m.guidance.edition} edition`,
    m.guidance.amendment_date &&
      `Guidance amendment: ${new Date(m.guidance.amendment_date)
        .toLocaleDateString("en-GB", { day: "numeric", month: "long",
                                      year: "numeric", timeZone: "UTC" })}.`,
  ].filter(Boolean).join(" ");
  return (
    <div className="card methodology-status">
      <h3>Assessment methodology</h3>
      <p>
        <strong>{m.professionally_verified
          ? "Professionally verified"
          : m.verification_status === "unverified" ||
            m.verification_status === "pending_ecologist_review"
          ? "Expert verification pending" : m.verification_status}</strong>
        {" · "}
        {m.survey_type || "survey"} · {m.jurisdiction || "jurisdiction n/a"}
      </p>
      {m.verification?.reviewer_name && (
        <p className="hint">
          Verified by {m.verification.reviewer_name}
          {m.verification.professional_registration
            ? ` (${m.verification.professional_registration})` : ""}
          {m.verification.verified_at
            ? ` on ${m.verification.verified_at}` : ""}.
        </p>
      )}
      {guidanceBits && <p className="hint">{guidanceBits}</p>}
      <p className="hint"><strong>Assessment limitation:</strong> {m.limitation}</p>
    </div>
  );
}
