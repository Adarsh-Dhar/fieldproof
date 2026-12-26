import { createContext, useContext } from "react";
import type { SessionUser } from "../api/client";

export interface AuthInfo {
  user: SessionUser | null;
  /** Backend-enforced permission strings for the current session
   *  (empty until /auth/me resolves, or when it cannot be fetched). */
  permissions: string[];
  /** True when the session holds `permission`. The default context
   *  (tests, unauthenticated renders) is permissive — the backend is
   *  always the enforcement point; this only shapes the UI. */
  can: (permission: string) => boolean;
  logout: () => void;
}

/** Authenticated identity for the topbar user menu. Provided by AuthGate. */
export const AuthContext = createContext<AuthInfo>({
  user: null,
  permissions: [],
  can: () => true,
  logout: () => {},
});

export function useAuth(): AuthInfo {
  return useContext(AuthContext);
}
