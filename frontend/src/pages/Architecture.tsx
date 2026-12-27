import { Link } from "react-router-dom";
import {
  ArrowRight, Bot, CheckCircle2, FileSearch, GitBranch, ShieldCheck,
  UserCheck, Workflow,
} from "lucide-react";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";
import Badge from "../components/ui/Badge";

interface AgentSpec {
  name: string;
  label: string;
  role: string;
  boundary: string;
  kind: "autonomous" | "deterministic" | "human";
}

/** Mirrors fieldproof/agents.py SPECS — keep in sync with the backend. */
const AGENTS: AgentSpec[] = [
  {
    name: "intake",
    label: "Intake",
    role: "Extracts checkable claims from the report — exact quotations, " +
          "page locators and disclosed limitations.",
    boundary: "Cannot invent or paraphrase quotations; cannot approve a run.",
    kind: "autonomous",
  },
  {
    name: "coverage",
    label: "Coverage",
    role: "Explains spatial, route and habitat findings and the claims they affect.",
    boundary: "Cannot change or dismiss deterministic findings.",
    kind: "autonomous",
  },
  {
    name: "timing",
    label: "Timing",
    role: "Explains survey timing, weather and effort findings.",
    boundary: "Cannot turn review indicators into automatic failures.",
    kind: "autonomous",
  },
  {
    name: "methodology",
    label: "Methodology",
    role: "Explains documentation gaps and disclosed deviations.",
    boundary: "Cannot infer competence from a missing qualification name.",
    kind: "autonomous",
  },
  {
    name: "integrity",
    label: "Integrity",
    role: "Explains record integrity and taxonomy consistency issues.",
    boundary: "Cannot identify species from photos or treat missing " +
             "records as absence.",
    kind: "autonomous",
  },
  {
    name: "claim_auditor",
    label: "Claim Auditor",
    role: "Judges each extracted claim against original evidence and findings, " +
          "producing a structured verdict with cited evidence.",
    boundary: "Cannot cite unseen evidence or approve a run.",
    kind: "autonomous",
  },
  {
    name: "reviewer",
    label: "Adversarial Reviewer",
    role: "Independently tries to break each verdict — passed too easily or " +
          "judged too harshly — and can force a bounded revision loop.",
    boundary: "Cannot write audit records or approve a run.",
    kind: "autonomous",
  },
  {
    name: "remediation",
    label: "Remediation Planner",
    role: "Proposes one closing action and its closing test for every finding.",
    boundary: "Cannot certify that remediation was performed or a finding " +
             "resolved.",
    kind: "autonomous",
  },
];

const KIND_META = {
  autonomous: { label: "Autonomous agent", tone: "info" as const,
                blurb: "LLM specialist with a narrow role and read-only tools." },
  deterministic: { label: "Deterministic check", tone: "accent" as const,
                   blurb: "Code-enforced rule — same input, same result, no model." },
  human: { label: "Human-controlled", tone: "warning" as const,
           blurb: "Recorded by an authenticated reviewer; AI never decides." },
};

const FLOW = [
  { icon: FileSearch, title: "Evidence ingestion",
    text: "Files are snapshotted and hashed; an immutable manifest binds " +
          "the audit to exactly what was submitted." },
  { icon: Bot, title: "Intake",
    text: "The intake agent extracts every checkable claim with exact " +
          "quotations and source locators." },
  { icon: GitBranch, title: "Four parallel check branches",
    text: "Coverage, timing, methodology and integrity run as deterministic " +
          "checks first; specialist agents then explain the results." },
  { icon: ShieldCheck, title: "Claim audit + guardrails",
    text: "The claim auditor weighs each claim against evidence; " +
          "deterministic guardrails constrain unsupported verdicts and " +
          "invalid citations." },
  { icon: Workflow, title: "Adversarial challenge",
    text: "The reviewer tries to break each verdict in both directions; " +
          "challenges trigger a bounded revision loop." },
  { icon: CheckCircle2, title: "Remediation plan",
    text: "Every finding gets one action and a closing test — the cheapest " +
          "honest fix, not an automatic resolution." },
  { icon: UserCheck, title: "Human approval",
    text: "An authenticated reviewer approves or rejects. The audit pauses " +
          "until a person decides." },
  { icon: ArrowRight, title: "Evidence-driven re-audit",
    text: "Corrected evidence produces a new manifest and a new run; " +
          "findings are compared, never silently overwritten." },
];

export default function Architecture() {
  return (
    <section>
      <PageHeader
        title="Agent architecture"
        subtitle={"Eight specialist agents, deterministic ecological " +
                  "checks, adversarial claim review and human oversight — " +
                  "every decision traceable to its evidence."} />

      <Card title="Control legend">
        <div className="arch-legend">
          {(Object.keys(KIND_META) as (keyof typeof KIND_META)[]).map((k) => (
            <div className="arch-legend-item" key={k}>
              <Badge tone={KIND_META[k].tone}>{KIND_META[k].label}</Badge>
              <p className="hint">{KIND_META[k].blurb}</p>
            </div>
          ))}
        </div>
        <p className="hint">
          Agents only read evidence and return structured output — code
          writes all records. Model reasoning that merely mentions an
          evidence ID is not a verified citation; structured citations are
          validated against run records.
        </p>
      </Card>

      <Card title="Execution pipeline">
        <div className="arch-flow">
          {FLOW.map((step, i) => (
            <div className="arch-flow-step" key={step.title}>
              <span className="arch-flow-num">{i + 1}</span>
              <step.icon size={16} aria-hidden />
              <strong>{step.title}</strong>
              <p>{step.text}</p>
            </div>
          ))}
        </div>
      </Card>

      <Card title="The eight specialist agents">
        <p className="hint" style={{ marginTop: 0 }}>
          Each agent has a narrow role, read-only tools and an explicit
          boundary — what it <em>cannot</em> do is part of the design.
        </p>
        <div className="arch-agent-grid">
          {AGENTS.map((a) => (
            <div className="arch-agent" key={a.name}>
              <div className="arch-agent-head">
                <strong>{a.label}</strong>
                <code>{a.name}</code>
              </div>
              <p>{a.role}</p>
              <p className="arch-agent-boundary">
                <ShieldCheck size={12} aria-hidden /> {a.boundary}
              </p>
            </div>
          ))}
        </div>
      </Card>

      <Card title="See it live">
        <p className="hint" style={{ marginTop: 0 }}>
          The <Link to="/audit/summary">Audit execution</Link> page shows the
          Execution Observatory — real agent attempts, tool calls, retries,
          guardrail interventions and handoffs recorded for each run.
          Walkthroughs and recorded runs distinguish live model execution
          from clearly labelled offline scripted mode.
        </p>
        <p>
          <Link className="btn btn-secondary btn-md" to="/audit/summary">
            Open audit execution
          </Link>{" "}
          <Link className="btn btn-ghost btn-md" to="/presentation">
            Presenter walkthrough
          </Link>
        </p>
      </Card>
    </section>
  );
}
