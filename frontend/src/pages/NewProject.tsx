import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type ProjectIn, type SurveyModuleInfo } from "../api/client";
import { useAuth } from "../context/AuthContext";
import Card from "../components/ui/Card";

export default function NewProject() {
  const nav = useNavigate();
  const { can } = useAuth();
  const [f, setF] = useState<ProjectIn>({
    name: "", lat: 52.0, lon: -1.5, jurisdiction: "England",
    survey_type: "NBW", timezone: "Europe/London", as_of: "",
    required_seasons: [], data_classification: "synthetic",
  });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof ProjectIn, v: any) => setF({ ...f, [k]: v });
  const [modules, setModules] = useState<SurveyModuleInfo[]>([]);
  useEffect(() => {
    // If the catalogue cannot load, the form still creates NBW projects.
    Promise.resolve(api.surveyModules?.())
      .then((m) => setModules((m ?? []).filter((x) => x.enabled_for_new_projects)))
      .catch(() => setModules([]));
  }, []);
  const selected = modules.find(
    (m) => m.id === (f.survey_module_id ?? "england.nbw"));

  function choose(id: string) {
    const m = modules.find((x) => x.id === id);
    if (m) setF({ ...f, survey_module_id: m.id, survey_type: m.survey_type,
                  jurisdiction: m.jurisdiction, timezone: m.timezone });
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const r: any = await api.createProject(
        { ...f, required_seasons: f.required_seasons ?? [] });
      const id = r?.project ?? f.name;
      nav(`/projects/${encodeURIComponent(id)}/evidence/files`);
    } catch (ex: any) { setErr(String(ex.message ?? ex)); }
    finally { setBusy(false); }
  }

  if (!can("projects.manage")) {
    return (
      <section>
        <h1>New project</h1>
        <Card>
          <p>Your role does not permit creating projects. Ask a project
            manager or administrator to create the project, or sign in
            with an account that has project-management access.</p>
        </Card>
      </section>
    );
  }

  return (
    <section>
      <h1>New project</h1>
      <form className="card" onSubmit={submit}>
        <label>Name <input required value={f.name}
          onChange={(e) => set("name", e.target.value)} /></label>
        <div className="row">
          <label>Latitude <input required type="number" step="any" value={f.lat}
            onChange={(e) => set("lat", +e.target.value)} /></label>
          <label>Longitude <input required type="number" step="any" value={f.lon}
            onChange={(e) => set("lon", +e.target.value)} /></label>
        </div>
        <div className="row">
          <label>Jurisdiction <input value={f.jurisdiction ?? "England"} disabled /></label>
          {modules.length > 1 ? (
            <label>Survey method
              <select value={f.survey_module_id ?? "england.nbw"}
                onChange={(e) => choose(e.target.value)}>
                {modules.map((m) => (
                  <option key={m.id} value={m.id}>{m.display_name}</option>
                ))}
              </select>
            </label>
          ) : (
            <label>Survey type <input value={f.survey_type ?? "NBW"} disabled /></label>
          )}
          <label>Timezone <input value={f.timezone ?? "Europe/London"} disabled /></label>
        </div>
        {selected && (
          <p className="hint">
            Evidence needed: a report, {selected.required_files.join(", ")}
            {selected.geo_layers.length > 0 && ` and ${selected.geo_layers.join(", ")}`}.
            {" "}Review status: {selected.validation_status.replace(/_/g, " ")}.
            {selected.id !== "england.nbw" &&
              " Prototype only: not for professional reliance."}
          </p>
        )}
        <label>Assessment date (optional) <input type="date" value={f.as_of}
          onChange={(e) => set("as_of", e.target.value)} /></label>
        <fieldset>
          <legend>Required seasons</legend>
          {["spring", "summer", "autumn", "winter"].map((s) => (
            <label key={s} className="inline">
              <input type="checkbox"
                checked={(f.required_seasons ?? []).includes(s)}
                onChange={(e) => set("required_seasons",
                  e.target.checked
                    ? [...(f.required_seasons ?? []), s]
                    : (f.required_seasons ?? []).filter((x) => x !== s))} />
              {s}
            </label>
          ))}
        </fieldset>
        <label>Data classification
          <select value={f.data_classification}
            onChange={(e) => set("data_classification", e.target.value)}>
            <option value="synthetic">synthetic</option>
            <option value="real">real</option>
            <option value="unspecified">unspecified</option>
          </select>
        </label>
        {err && <p className="error">{err}</p>}
        <button disabled={busy}>{busy ? "Creating…" : "Create project"}</button>
      </form>
    </section>
  );
}
