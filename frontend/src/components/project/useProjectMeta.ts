import { useEffect, useState } from "react";
import { api } from "../../api/client";

export interface ProjectMeta {
  name?: string;
  lat?: number;
  lon?: number;
  jurisdiction?: string;
  survey_type?: string;
  survey_module_id?: string;
  timezone?: string;
  as_of?: string;
  required_seasons?: string[];
  data_classification?: string;
  is_demo?: boolean;
  demo_scenario?: string;
  demo_correction_applied?: boolean;
  [key: string]: any;
}

const cache = new Map<string, ProjectMeta>();
const inflight = new Map<string, Promise<ProjectMeta | null>>();

function fetchMeta(id: string): Promise<ProjectMeta | null> {
  let p = inflight.get(id);
  if (!p) {
    p = api.projectMeta(id).then((m) => {
      cache.set(id, m as ProjectMeta);
      return m as ProjectMeta;
    }).catch(() => null).finally(() => inflight.delete(id));
    inflight.set(id, p);
  }
  return p;
}

export function invalidateProjectMeta(id: string) {
  cache.delete(id);
}

/** Project metadata with a small module-level cache so the header,
 *  breadcrumbs and overview don't each refetch project.json. */
export function useProjectMeta(id: string) {
  const [meta, setMeta] = useState<ProjectMeta | null>(
    id ? cache.get(id) ?? null : null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!id) { setMeta(null); return; }
    const cached = cache.get(id);
    if (cached) { setMeta(cached); return; }
    let live = true;
    setLoading(true);
    fetchMeta(id).then((m) => { if (live) setMeta(m); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [id]);

  return { meta, loading };
}
