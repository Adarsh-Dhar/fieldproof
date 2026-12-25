import type { DemoScenario } from "../../api/client";

export default function ScenarioCard({ scenario, selected, onSelect }: {
  scenario: DemoScenario;
  selected: boolean;
  onSelect: (id: string) => void;
}) {
  return (
    <button type="button"
            className={`card scenario-card${selected ? " selected" : ""}`}
            onClick={() => onSelect(scenario.id)}>
      <div className="project-card-head">
        <strong>{scenario.title}</strong>
        <span className="badge">{scenario.difficulty}</span>
      </div>
      <div className="hint">{scenario.id}</div>
      <p className="scenario-desc">{scenario.description}</p>
      <div className="hint">
        Recommended mode: {scenario.recommended_mode}
      </div>
    </button>
  );
}
