"""Entry point for `adk web .` and `adk run fieldproof`."""
from google.adk.apps import App, ResumabilityConfig

from .workflow import build_workflow

root_agent = build_workflow()
app = App(name="fieldproof", root_agent=root_agent,
          resumability_config=ResumabilityConfig(is_resumable=True))
