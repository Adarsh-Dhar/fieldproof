// Auth0 SSO client — enabled only when the backend reports Auth0
// configuration via GET /auth/config (FIELDPROOF_AUTH0_* on the server).
// The SPA never stores secrets; tokens live in Auth0's cache.
import { createAuth0Client, type Auth0Client } from "@auth0/auth0-spa-js";

export interface Auth0Config {
  domain: string;
  audience: string;
  client_id: string;
}

// `||` not `??`: an empty baked VITE_API_URL must still fall back to /api.
const BASE = (import.meta as any).env?.VITE_API_URL || "/api";
const REDIRECT_URI = `${window.location.origin}/`;

let cfg: Auth0Config | null | undefined;
let clientPromise: Promise<Auth0Client | null> | null = null;

/** Fetch the backend's public auth config once; null when SSO is off. */
export async function auth0Config(): Promise<Auth0Config | null> {
  if (cfg !== undefined) return cfg;
  try {
    const r = await fetch(`${BASE}/auth/config`);
    const j = r.ok ? await r.json() : null;
    cfg = j?.auth0?.enabled ? (j.auth0 as Auth0Config) : null;
  } catch {
    cfg = null;
  }
  return cfg;
}

function getClient(): Promise<Auth0Client | null> {
  if (!clientPromise) {
    clientPromise = (async () => {
      const c = await auth0Config();
      if (!c) return null;
      return createAuth0Client({
        domain: c.domain,
        clientId: c.client_id,
        authorizationParams: {
          redirect_uri: REDIRECT_URI,
          audience: c.audience,
        },
        cacheLocation: "memory",
      });
    })();
  }
  return clientPromise;
}

/** Complete the Auth0 redirect callback if the URL carries code/state. */
export async function handleAuth0Redirect(): Promise<void> {
  const cl = await getClient();
  if (!cl) return;
  const search = window.location.search;
  if (!search.includes("code=") && !search.includes("state=")) return;
  await cl.handleRedirectCallback();
  window.history.replaceState({}, "",
    window.location.pathname + window.location.hash);
}

export async function auth0Login(): Promise<void> {
  const cl = await getClient();
  if (cl) await cl.loginWithRedirect();
}

export async function auth0Logout(): Promise<void> {
  const cl = await getClient();
  if (cl) await cl.logout({ logoutParams: { returnTo: REDIRECT_URI } });
}

/** Access token for API calls, or null when SSO isn't in use. */
export async function getAuth0Token(): Promise<string | null> {
  const cl = await getClient();
  if (!cl || !(await cl.isAuthenticated())) return null;
  try {
    return (await cl.getTokenSilently()) ?? null;
  } catch {
    return null;
  }
}

/** Auth0 profile claims for the signed-in user (display only). */
export async function getAuth0User(): Promise<Record<string, any> | null> {
  const cl = await getClient();
  if (!cl || !(await cl.isAuthenticated())) return null;
  return (await cl.getUser()) ?? null;
}
