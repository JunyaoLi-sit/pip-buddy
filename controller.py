"""Bounded JSON-action agent. Only the host executes allowlisted tools."""
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from tools import CASES, TOOL_DESCRIPTIONS, inspect_case, run_checks

ROOT = Path(__file__).resolve().parent
DEFAULT_TASK = "Investigate this program and explain the most important result to a beginner."
TOOLS = {"inspect_case": inspect_case, "run_checks": run_checks}


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["inspect_case", "run_checks", "final"]
    case_id: str
    reason: str = Field(min_length=1, max_length=500)
    requirement: str = ""
    evidence_excerpt: str = ""
    finding: str = ""
    next_step: str = ""
    limitation: str = ""


class GeminiPlanner:
    def __init__(self, key, model):
        from google import genai
        from google.genai import types
        self.client = genai.Client(api_key=key, http_options=types.HttpOptions(
            timeout=25000, retry_options=types.HttpRetryOptions(attempts=1)))
        self.model = model

    def __call__(self, history):
        from google.genai import types
        response = self.client.models.generate_content(
            model=self.model,
            contents=json.dumps(history),
            config=types.GenerateContentConfig(
                system_instruction=(ROOT / "system_prompt.txt").read_text(encoding="utf-8"),
                response_mime_type="application/json", response_json_schema=Action.model_json_schema(),
                temperature=0.2, max_output_tokens=2400))
        return response.text

    def close(self):
        self.client.close()


def check_status(result):
    if result.get("status") == "timeout":
        return "Test tool timed out; no completed test result"
    code = result.get("exit_code")
    if code == 0:
        return "Supplied checks passed"
    if code == 1:
        return "Supplied checks failed (see pytest output)"
    return "Test tool could not complete normally; no confirmed program defect"


def investigate(case_id, task, planner, model="test double", on_event=None):
    if case_id not in CASES:
        raise ValueError("Unsupported classroom case.")
    if not task.strip() or len(task) > 2000:
        raise ValueError("Enter a request between 1 and 2,000 characters.")
    run = {"case_id": case_id, "task": task, "model": model,
           "created_at": datetime.now(timezone.utc).isoformat(),
           "origin": "live", "trace": [], "observations": {},
           "model_calls": 0, "tool_calls": 0, "report": None, "error": None}
    history = [{"task": task, "case_id": case_id, "tools": TOOL_DESCRIPTIONS,
                "limits": "4 tool executions; 5 model calls. Both tools required before final."}]

    def record(event):
        run["trace"].append(event)
        if on_event:
            on_event(event)

    for _ in range(5):
        run["model_calls"] += 1
        try:
            raw = planner(history)
        except Exception as exc:
            # Do not display provider exception text: it may include request/credential data.
            code = str(getattr(exc, "code", ""))
            run["error"] = ("Model quota reached. Try later or replay a saved run." if code == "429"
                            else "Model service unavailable or timed out. The owner should check configuration; you can replay a saved run.")
            record({"action": "service_error", "reason": run["error"], "next": "Stopped safely."})
            return run
        try:
            action = Action.model_validate_json(raw)
            if action.case_id != case_id:
                raise ValueError("The action must use the selected case ID.")
            if action.action == "final":
                if set(run["observations"]) != set(TOOLS):
                    raise ValueError("Inspect the case and run checks before concluding.")
                obs = run["observations"]
                if action.requirement not in obs["inspect_case"]["requirements"]:
                    raise ValueError("Quote one exact inspected requirement.")
                output = obs["run_checks"].get("output", "")
                if not action.evidence_excerpt.strip() or action.evidence_excerpt not in output:
                    raise ValueError("Quote a nonempty exact substring of the returned test output.")
                if not all(s.strip() for s in (action.finding, action.next_step, action.limitation)):
                    raise ValueError("Include finding, next step, and limitation.")
                run["report"] = action.model_dump()
                record({"action": "final", "reason": action.reason,
                        "next": "Show report grounded in both returned observations."})
                return run
            if run["tool_calls"] >= 4:
                raise ValueError("Tool budget exhausted. Use available observations to request final.")
        except (ValueError, TypeError) as exc:
            feedback = {"controller_feedback": str(exc)[:900]}
            history.extend([{"model_action": str(raw)[:5000]}, feedback])
            record({"action": "rejected_action", "reason": feedback["controller_feedback"],
                    "next": "Ask the model for a corrected action within the same budget."})
            continue
        run["tool_calls"] += 1
        try:
            result = TOOLS[action.action](case_id)
        except Exception:
            run["error"] = "The classroom tool failed to start. This does not confirm a bug in the program."
            record({"action": action.action, "reason": action.reason,
                    "result": {"status": "tool_error"}, "next": run["error"]})
            return run
        run["observations"][action.action] = result
        history.extend([{"model_action": action.model_dump()}, {"tool_observation": result}])
        record({"action": action.action, "reason": action.reason, "result": result,
                "next": "Return this observation to the model for its next decision."})
    run["error"] = "Stopped at the five-model-call limit without a valid final report. Review the observed evidence or try a fresh run."
    return run
