# Pip Developer Buddy

Pip reads a small Python example, runs its supplied tests, and explains the observed behavior in plain language.
https://pip-buddy-junyao.streamlit.app/ 

## Contributor

Junyao Li

## Use Pip

Select an example, enter a request, and click **Run my buddy**. The activity trace shows real tool actions; the final report explains the results. **Saved replay** is clearly labeled as earlier evidence. Switching examples clears the previous result, and **Reset** restores the defaults.

Only bundled examples execute. The calculator intentionally demonstrates a failing check; a failed program check does not mean the app crashed.

## Run locally

Use Python 3.11, install `requirements.txt`, configure `GEMINI_API_KEY` and `GEMINI_MODEL` through environment variables or Streamlit Secrets, then run `python -m streamlit run app.py`.

Default model: `gemini-3.5-flash-lite`. Keep real credentials out of source control. `case_requirements.json` describes expected program behavior and is used by the inspection tool. The supplied tests are executed by the app. Passing these tests does not prove complete correctness.
