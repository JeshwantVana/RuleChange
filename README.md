# RuleChange

RuleChange is a Streamlit research tool that explains regulation text for a selected industry and ties claims to exact source quotes.

It is not legal advice.

## Setup

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Add this key to `.streamlit/secrets.toml`:

```toml
GEMINI_API_KEY = "your-key"
```

Do not print or commit the key.

## Run

```bash
.venv/bin/python -m streamlit run app.py
```

Open the local URL shown by Streamlit.

## Tests

Run mock unit tests without an API call:

```bash
.venv/bin/python -m pytest
```

Review the 10 sample rules against the live Gemini API:

```bash
.venv/bin/python tests/run_real_samples.py
```

The model name is stored as `MODEL` in `analyze.py`.
