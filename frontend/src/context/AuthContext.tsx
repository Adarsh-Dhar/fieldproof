import { createContext, useContext } from "react";
import type { SessionUser } from "../api/client";

export interface AuthInfo {
  user: SessionUser | null;
  logout: () => void;
}

/** Authenticated identity for the topbar user menu. Provided by AuthGate. */
export const AuthContext = createContext<AuthInfo>({
  user: null,
  logout: () => {},
});

export function useAuth(): AuthInfo {
  return useContext(AuthContext);
}
