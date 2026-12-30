# Auth0 SSO setup

> **Status:** Auth0 is **optional for local development** but **required
> for the current production Render configuration** — `render.yaml` sets
> `FIELDPROOF_REQUIRE_AUTH0: "1"`, so the production service refuses to
> start unless the `FIELDPROOF_AUTH0_DOMAIN` / `_AUDIENCE` / `_CLIENT_ID`
> trio is complete. Self-service registration is disabled in production
> (`FIELDPROOF_ALLOW_SELF_REGISTRATION: "0"`), and password / shared
> API-key login is **not** the production fallback — it exists only for
> local development and trusted service-to-service calls.

FieldProof supports Auth0 as the **identity provider only** — Auth0 proves
*who* the user is; roles, permissions and professional-credential status
remain in the FieldProof database and are managed in the app as usual.

Auth0 issues RS256 JWT access tokens; the backend verifies them against
the tenant JWKS (`fieldproof/auth/auth0.py`). On first login a FieldProof
user record is auto-provisioned (linked by `sub`, falling back to email).
Every externally provisioned account starts as `read_only_auditor` — an
administrator then assigns the real role and verifies credentials in the
app. Auth0 can never create an administrator.

## 1. Auth0 tenant — applications

1. **Applications → Create Application → Single Page Application**
   (not "Regular Web Application" — the React SPA uses PKCE via
   `@auth0/auth0-spa-js`).
2. In the app's **Settings**:
   - **Allowed Callback URLs**: `https://<your-app>.vercel.app/`
     (also `http://localhost:5173/` for local dev)
   - **Allowed Logout URLs**: same origins
   - **Allowed Web Origins**: same origins
3. Copy the **Client ID** → `FIELDPROOF_AUTH0_CLIENT_ID`.
   Copy the **Domain** (e.g. `your-tenant.us.auth0.com` or your custom
   domain) → `FIELDPROOF_AUTH0_DOMAIN`.

## 2. Auth0 tenant — API (audience)

The SPA requests an access token for a custom API so the backend can
verify `aud`:

1. **Applications → APIs → Create API**
   - **Identifier** (audience): e.g. `https://fieldproof-api`
   - Signing algorithm: **RS256**
2. Copy the identifier → `FIELDPROOF_AUTH0_AUDIENCE`.

## 3. Post Login Action — required claims

The backend **requires** a verified email. Auth0 access tokens do not
carry `email_verified` by default, so create an Auth0 **Action**
(Login / Post Login flow) that sets the namespaced claims:

```js
exports.onExecutePostLogin = async (event, api) => {
    api.accessToken.setCustomClaim(
        "https://fieldproof/email_verified",
        event.user.email_verified === true
    );

    api.accessToken.setCustomClaim(
        "https://fieldproof/email",
        event.user.email || ""
    );

    api.accessToken.setCustomClaim(
        "https://fieldproof/name",
        event.user.name || event.user.email || ""
    );
};
```

Without `https://fieldproof/email_verified: true` (or a standard
`email_verified: true` claim) every Auth0 sign-in is rejected with 401.

An optional `https://fieldproof/role` claim may also be set from
`event.user.app_metadata.fieldproof_role`, but it is **not** used for
provisioning — external accounts always start as `read_only_auditor`.

## 4. Render env vars

Set on the `fieldproof-api` service (already `sync: false` placeholders
in `render.yaml`):

| Var | Value |
|---|---|
| `FIELDPROOF_AUTH0_DOMAIN` | tenant domain |
| `FIELDPROOF_AUTH0_AUDIENCE` | API identifier from §2 |
| `FIELDPROOF_AUTH0_CLIENT_ID` | SPA client id from §1 |

No Vercel env vars are needed — the SPA reads the config from the
public `GET /auth/config` endpoint.

## 5. Verify

- `curl https://<render>/auth/config` → `{"auth0":{"enabled":true,...}}`
- Open the Vercel URL → "Continue with SSO" → after callback you land
  signed in; check the "Signed in as …" badge and that `/auth/me`
  shows your provisioned role.
- Suspend the user in FieldProof (admin → users) → next API call 401s.
- With the three env vars unset **locally**, behaviour is unchanged
  (password + API-key login only). This is a development convenience —
  the deployed Render service sets `FIELDPROOF_REQUIRE_AUTH0=1` and will
  not start without Auth0 configured.
