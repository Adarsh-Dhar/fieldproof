import type { DemoStep } from "../../api/demoUtils";

export interface StepState {
  step: DemoStep;
  complete: boolean;
  /** Step currently being worked on (first incomplete). */
  current: boolean;
}

/** Ordered guided-walkthrough list. Each actionable step opens the real
 *  app route for the demo project via the parent's onOpen handler. */
export default function DemoStepper({ states, onOpen, busy }: {
  states: StepState[];
  onOpen: (step: DemoStep) => void;
  busy?: boolean;
}) {
  return (
    <ol className="demo-steps">
      {states.map(({ step, complete, current }) => (
        <li key={step.id}
            className={`demo-step${complete ? " done" : ""}${current ? " current" : ""}`}>
          <div className="demo-step-head">
            <span className="demo-step-marker">
              {complete ? "✓" : "•"}
            </span>
            <strong>{step.title}</strong>
            {complete && <span className="badge">done</span>}
            {current && !complete && <span className="badge">next</span>}
          </div>
          <p className="hint">{step.description}</p>
          {step.route && (
            <button className="link" disabled={busy}
                    onClick={() => onOpen(step)}>
              Open {step.route} →
            </button>
          )}
        </li>
      ))}
    </ol>
  );
}
