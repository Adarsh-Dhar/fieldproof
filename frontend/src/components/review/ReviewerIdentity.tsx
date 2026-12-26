import { getCurrentUser } from "../../api/client";

const CREDENTIAL_LABEL: Record<string, string> = {
  unverified: "unverified",
  submitted: "submitted — awaiting verification",
  verified: "verified",
  rejected: "rejected",
  expired: "expired",
};

/** Authenticated reviewer identity shown in place of editable name/role
 *  fields. Renders nothing for service-key or anonymous sessions, where
 *  the backend still requires an explicitly entered reviewer name. */
export default function ReviewerIdentity() {
  const u = getCurrentUser();
  if (!u || u.is_user !== true) return null;
  const creds = u.credentials_status
    ? CREDENTIAL_LABEL[u.credentials_status] ?? u.credentials_status
    : "unverified";
  return (
    <p className="hint" data-testid="reviewer-identity">
      Recording as <strong>{u.full_name || u.email}</strong>
      {" "}· application role <code>{u.role}</code>
      {" "}· professional credentials <strong>{creds}</strong>.
      {" "}Identity is taken from your authenticated session — it cannot be
      edited here.
    </p>
  );
}
