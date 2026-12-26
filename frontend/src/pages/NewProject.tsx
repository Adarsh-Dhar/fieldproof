import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type ProjectIn } from "../api/client";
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
          <label>Survey type <input value={f.survey_type ?? "NBW"} disabled /></label>
          <label>Timezone <input value={f.timezone ?? "Europe/London"} disabled /></label>
        </div>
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
