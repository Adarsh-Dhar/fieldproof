"""Run an audit from the terminal:  python -m fieldproof.cli flawed --offline"""
import argparse
import asyncio
import json
from pathlib import Path

from google.adk.apps import App, ResumabilityConfig
from google.adk.runners import InMemoryRunner, Runner
from google.genai import types

from . import store
from .offline import OfflineModel
from .workflow import build_workflow

USER_ID = "local"
APP_NAME = "fieldproof"


def _runner(app: App, session_service=None):
    """In-memory runner for tests/CLI, or a Runner on a persistent session DB."""
    if session_service is None:
        return InMemoryRunner(app=app)
    return Runner(app=app, session_service=session_service)


def _app(offline: bool, model=None, on_run_created=None,
         fault_injector=None, cancel_event=None,
         api_key: str | None = None) -> App:
    wf = build_workflow(model or (OfflineModel() if offline else None), offline,
                        on_run_created=on_run_created,
                        fault_injector=fault_injector,
                        cancel_event=cancel_event, api_key=api_key)
    return App(name=APP_NAME, root_agent=wf,
               resumability_config=ResumabilityConfig(is_resumable=True))


async def _collect(runner, session_id: str, message, invocation_id=None):
    """Run the workflow once; return (pause_call, result, invocation_id)."""
    pause = result = inv = error = None
    async for e in runner.run_async(user_id=USER_ID, session_id=session_id,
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


async def _send_reply(runner, session_id: str, info: dict, reply) -> dict:
    """Send the reviewer's function_response and collect the final output."""
    answer = types.FunctionResponse(id=info["interrupt_id"],
                                    name="adk_request_input", response=reply)
    _, result, _ = await _collect(
        runner, session_id,
        types.Content(role="user", parts=[types.Part(function_response=answer)]),
        invocation_id=info.get("invocation_id"))
    return result or {"run_id": info["run_id"], "decision": "pending"}


def _call_decide(decide, message: str, run_id: str):
    try:
        return decide(message, run_id=run_id)
    except TypeError:
        # Older decide(message) callbacks without the run_id parameter.
        return decide(message)


async def audit(project: str, offline=False, model=None, decide=None,
                session_service=None, on_pause=None, on_run_created=None,
                fault_injector=None, cancel_event=None,
                api_key: str | None = None) -> dict:
    """Run one audit. `decide(message, run_id)` returns the reviewer's reply
    dict; None leaves a draft.

    `session_service` persists ADK session state (e.g. SqliteSessionService) so
    a paused audit can be resumed by `resume()` even after a restart.
    `on_pause(info)` is invoked once the workflow pauses for human review;
    info carries session_id, invocation_id, interrupt_id, run_id and message.
    `cancel_event` is an optional threading.Event: setting it cooperatively
    stops the workflow with an AuditCancelled error at the next checkpoint.
    """
    def _on_run_created(run_id: str) -> None:
        # Freeze the deployed rulebook + verification state into the run's
        # immutable metadata before ingestion proceeds, so later rulebook
        # edits cannot rewrite what this audit actually used.
        try:
            from .surveys import verification as rulebook_verification
            rulebook_verification.capture_run_snapshot(run_id, project)
        except Exception:
            pass
        if on_run_created:
            on_run_created(run_id)

    runner = _runner(_app(offline, model, on_run_created=_on_run_created,
                          fault_injector=fault_injector,
                          cancel_event=cancel_event, api_key=api_key),
                     session_service)
    session = await runner.session_service.create_session(app_name=APP_NAME,
                                                          user_id=USER_ID)
    pause, result, inv = await _collect(
        runner, session.id,
        types.Content(role="user", parts=[types.Part(text=project)]))
    if not pause:
        return result
    run_id = pause.id.removeprefix("approval-")
    info = {"session_id": session.id, "invocation_id": inv,
            "interrupt_id": pause.id, "run_id": run_id,
            "message": pause.args.get("message")}
    if on_pause:
        on_pause(info)
    reply = _call_decide(decide, info["message"], run_id) if decide else None
    if reply is None:
        return {"run_id": run_id, "decision": "pending"}
    return await _send_reply(runner, session.id, info, reply)


async def resume(info: dict, decide=None, session_service=None,
                 offline=False, model=None) -> dict:
    """Resume an audit paused at human review, in a fresh runner.

    `info` is the dict previously handed to `on_pause` (session_id,
    invocation_id, interrupt_id, run_id, message). Used after a restart: the
    ADK session lives in `session_service`, so the workflow picks up exactly
    where it paused.
    """
    runner = _runner(_app(offline, model), session_service)
    session = await runner.session_service.get_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=info["session_id"])
    if session is None:
        raise RuntimeError(f"ADK session {info['session_id']} not found; "
                           "the audit cannot be resumed")
    reply = _call_decide(decide, info.get("message") or "",
                         info["run_id"]) if decide else None
    if reply is None:
        return {"run_id": info["run_id"], "decision": "pending"}
    return await _send_reply(runner, session.id, info, reply)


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
