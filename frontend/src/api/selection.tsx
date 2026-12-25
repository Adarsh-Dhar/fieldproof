import { useProjectSelection }
  from "../context/selectionContext";
import { Selectors } from "./Selectors";
import { FALLBACK } from "./selectionFallback";

export function useSelection() {
  const ctx = useProjectSelection();
  const sel = ctx ?? FALLBACK;
  return { ...sel, Selectors };
}
