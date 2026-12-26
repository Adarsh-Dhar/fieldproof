import type { ProjectSelection } from "../context/selectionContext";

export const FALLBACK: ProjectSelection = {
  projects: [], projectsLoaded: true, project: "",
  setProject: () => {},
  runId: "",
  runs: [],
  runsLoaded: false,
  runsProject: "",
  chooseRun: () => {},
  refreshRuns: async () => {},
  refreshProjects: async () => {},
  loadError: "",
};
