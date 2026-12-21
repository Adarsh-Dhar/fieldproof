"""Run an audit from the terminal:  python -m fieldproof.cli flawed --offline"""
import argparse
import asyncio
import json
from pathlib import Path

from google.adk.apps import App, ResumabilityConfig
from google.adk.runners import InMemoryRunner
from google.genai import types

from . import store
from .offline import OfflineModel
from .workflow import build_workflow


async def audit(project: str, offline=False, model=None, decide=None) -> dict:
    """Run one audit. `decide(message)` returns the reviewer's reply dict; None leaves a draft."""
    wf = build_workflow(model or (OfflineModel() if offline else None), offline)
    app = App(name="fieldproof", root_agent=wf, resumability_config=ResumabilityConfig(is_resumable=True))
    runner = InMemoryRunner(app=app)
    session = await runner.session_service.create_session(app_name="fieldproof", user_id="local")

    async def send(message, invocation_id=None):
        pause = result = inv = error = None
        async for e in runner.run_async(user_id="local", session_id=session.id,
                                        new_message=message, invocation_id=invocation_id):
            inv = e.invocation_id
            error = e.error_message or error
            for p in (e.content.parts if e.content else []) or []:
                if p.function_call and p.function_call.name == "adk_request_input":
                    pause = p.function_call
            if isinstance(e.output, dict) and "report" in e.output:
                result = e.output
        # A node-level agent failure that the workflow recovers from still sets
        # error_message on an event; only treat it as fatal if nothing completed.
        if error and result is None and pause is None:
            raise RuntimeError(error)
        return pause, result, inv

    pause, result, inv = await send(types.Content(role="user", parts=[types.Part(text=project)]))
    if not pause:
        return result
    run_id = pause.id.removeprefix("approval-")
    try:
        reply = decide(pause.args.get("message"), run_id=run_id) if decide else None
    except TypeError:
        # Older decide(message) callbacks without the run_id parameter.
        reply = decide(pause.args.get("message")) if decide else None
    if reply is None:
        return {"run_id": pause.id.removeprefix("approval-"), "decision": "pending"}
    answer = types.FunctionResponse(id=pause.id, name="adk_request_input", response=reply)
    return (await send(types.Content(role="user", parts=[types.Part(function_response=answer)]), inv))[1]


def ask_person(message: str, run_id: str | None = None):
    print("\n" + (message or ""))
    decision = input("approve / reject / (enter to leave as draft): ").strip()
    if not decision:
        return None
    ack = input("Confirm this is an evidence review, not a certification? [y/N]: ").strip().lower()
    return {"decision": decision, "reviewer": input("Your name: "),
            "acknowledge": ack == "y"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("project", help="folder name inside FIELDPROOF_PROJECTS")
    ap.add_argument("--offline", action="store_true", help="scripted model, no credentials")
    a = ap.parse_args()
    print(json.dumps(asyncio.run(audit(a.project, a.offline, decide=ask_person)), indent=2))
