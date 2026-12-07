import json
import os
from pathlib import Path

import streamlit as st

from controller import DEFAULT_TASK, GeminiPlanner, check_status, investigate
from tools import CASES

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="Pip · Bug Detective", page_icon="🔎", layout="centered")
st.markdown("""<style>
.stApp { background: #f6f5ef; }
h1, h2, h3 { color: #173f3b; }
[data-testid="stMetric"] { background: #e7eee7; padding: 12px; border-radius: 12px; }
</style>""", unsafe_allow_html=True)


def clear_result():
    st.session_state.pop("result", None)


def reset():
    for key in list(st.session_state):
        del st.session_state[key]
    st.session_state.case = "calculator"
    st.session_state.task = DEFAULT_TASK


def setting(name, default=""):
    try:
        return os.environ.get(name) or st.secrets.get(name, default)
    except st.errors.StreamlitSecretNotFoundError:
        return os.environ.get(name, default)


def show_event(event):
    st.markdown(f"**{event['action']}**")
    st.write(event["reason"])
    if "result" in event:
        st.json(event["result"], expanded=False)
    st.caption("Next: " + event["next"])


st.caption("THE CLASSROOM FIELD NOTEBOOK / PYTHON")
st.title("🔎 Meet Pip, your Bug Detective")
st.write("Pip reads a classroom Python program and runs its supplied tests to help you understand what happens. Follow the tool evidence, then get a plain-language finding and a useful next step.")
st.caption("By Junyao Li")
case_id = st.selectbox("Choose a classroom example", list(CASES),
                       format_func=lambda x: x.replace("_", " ").title(),
                       key="case", on_change=clear_result)
st.caption("Changing the example or request clears the previous result. Reset restores Calculator and the default request.")
task = st.text_area("What would you like Pip to investigate?", DEFAULT_TASK,
                    key="task", max_chars=2000, on_change=clear_result)
st.caption("Only bundled examples run. Use synthetic, nonconfidential task text.")
left, right = st.columns([3, 1])
run_clicked = left.button("Run my buddy", type="primary", use_container_width=True)
right.button("Reset", on_click=reset, use_container_width=True)
if run_clicked:
    clear_result()
    key = setting("GEMINI_API_KEY")
    model = setting("GEMINI_MODEL", "gemini-3.5-flash-lite")
    if not task.strip():
        st.warning("Enter a short investigation request first.")
    elif not key:
        st.error("Live model access is not configured. The app owner needs to configure the service. You can explore a labeled saved run below.")
    else:
        planner = None
        try:
            planner = GeminiPlanner(key, model)
            with st.status("Pip is gathering evidence…", expanded=True) as status:
                result = investigate(case_id, task, planner, model, show_event)
                st.session_state.result = result
                status.update(label="Investigation complete" if result["report"] else "Investigation stopped",
                              state="complete" if result["report"] else "error", expanded=False)
        except Exception:
            st.error("Could not initialize the investigation. The owner should check the model configuration. No live result was created.")
        finally:
            if planner:
                planner.close()

st.subheader("Saved replay")
with st.container(border=True):
    st.write("A replay shows earlier evidence; it never runs tools or calls the model.")
    replay_path = ROOT / "replays" / f"{case_id}.json"
    if replay_path.exists() and st.button("Load saved run for this case"):
        st.session_state.result = json.loads(replay_path.read_text(encoding="utf-8"))
        st.session_state.result["display_mode"] = "replay"
    if st.session_state.get("saved_live", {}).get("case_id") == case_id:
        if st.button("Replay my last completed live run"):
            st.session_state.result = dict(st.session_state.saved_live, display_mode="replay")

result = st.session_state.get("result")
if result and result["case_id"] == case_id:
    replay = result.get("display_mode") == "replay" or result["origin"] != "live"
    if replay:
        st.warning("CURRENT DISPLAY: SAVED REPLAY — earlier evidence, not a fresh run. No new tools or AI calls were made for this replay.")
    else:
        st.info("LIVE RUN — tool evidence collected during this investigation." if result["tool_calls"]
                else "LIVE ATTEMPT — stopped before any tool evidence was collected.")
    st.caption(f"Recorded {result['created_at']} · Model: {result['model']}")
    st.write("Original request:", result["task"])
    if result["origin"] != "live":
        st.caption("Bundled example: real local tool results with a human-authored explanation. This is not a recorded LLM run.")
    a, b = st.columns(2)
    a.metric("Tool executions", result["tool_calls"])
    b.metric("Model calls", result["model_calls"])
    with st.expander("Activity trace · actions, results, and next steps", expanded=True):
        st.caption("TOOL ACTIVITY: selected actions and returned data. The buddy’s explanation appears separately in the field report below.")
        for event in result["trace"]:
            show_event(event)
    if result.get("error"):
        st.error(result["error"])
    obs = result["observations"]
    if "run_checks" in obs:
        st.subheader("Observed test evidence")
        st.caption("ACTUAL TOOL OUTPUT: these results come from pytest, the program that compares actual behavior with expected behavior.")
        checks = obs["run_checks"]
        st.write(check_status(checks))
        if checks.get("exit_code") == 1:
            st.info("A program check failed; the website is still working. The Calculator example deliberately includes a bug so you can investigate its failing check." if case_id == "calculator"
                    else "A program check failed; this is a result to investigate, not a website crash. Read the output and the explanation below.")
        elif checks.get("exit_code") == 0:
            st.success("All supplied checks passed for this run. Other inputs may still need testing.")
        st.caption(f"Command: {checks.get('command', 'not completed')} · Exit status: {checks.get('exit_code', 'unavailable')}")
        st.caption("Exit 0 means the supplied checks passed. Exit 1 means a check failed. An AssertionError means an actual result differed from what a test expected.")
        st.code(checks.get("output", "No test output available."), language="text")
    report = result.get("report")
    if report:
        st.subheader("Pip’s field report")
        st.caption("BUDDY EXPLANATION: Pip interprets the evidence above. Suggested next steps are ideas for you to review, not completed repairs.")
        st.write("**Case:**", result["case_id"])
        st.write("**Written requirement:**", report["requirement"])
        st.write("**Test output excerpt:**")
        st.code(report["evidence_excerpt"], language="text")
        st.write("**Finding:**", report["finding"])
        st.write("**Suggested next step:**", report["next_step"])
        st.write("**Limitation:**", report["limitation"])
        if not replay:
            st.session_state.saved_live = result
        st.download_button("Save this trace as JSON", json.dumps(result, indent=2),
                           file_name=f"pip-{case_id}-trace.json", mime="application/json")
st.divider()
st.caption("Pip checks behavior. You decide whether a proposed change fits the requirements. Passing supplied tests does not prove a program is perfect.")
