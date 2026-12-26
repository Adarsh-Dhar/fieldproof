import { createContext, useContext } from "react";
import type { RunRef } from "../api/client";

export interface ProjectSelection {
  projects: string[];
  projectsLoaded: boolean;
  project: string;
  setProject: (p: string) => void;
  runId: string;
  runs: RunRef[];
  /** True once the active project's run list has resolved (or there is
   *  no active project). Lets the UI distinguish "no runs" from
   *  "runs still loading". */
  runsLoaded: boolean;
  /** The project the current `runs` array was fetched for — guards
   *  consumers against acting on a stale/empty list mid-switch. */
  runsProject: string;
  chooseRun: (id: string) => void;
  /** Re-fetch the active project's run list (e.g. after starting a new
   *  audit) so selectors and deep-link validation see the new run. */
  refreshRuns: () => Promise<void>;
  /** Re-fetch the project directory (e.g. after creating a project or
   *  when the URL names a project missing from the cached list). */
  refreshProjects: () => Promise<void>;
  loadError: string;
}

const SelectionContext = createContext<ProjectSelection | null>(null);

export function useProjectSelection(): ProjectSelection | null {
  return useContext(SelectionContext);
}

export { SelectionContext };
