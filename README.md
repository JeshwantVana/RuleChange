# RuleChange

![RuleChange demo: loading a Federal Register rule, choosing an industry, and getting quote-verified results](docs/demo.gif)

**Live app: [rulechange.streamlit.app](https://rulechange.streamlit.app)**

RuleChange explains what a federal regulation may mean for your business. Paste a rule or load it from the Federal Register, pick your industry, and get a breakdown of who is affected, what changes, deadlines, penalties, and costs. Every claim is tied to an exact quote from the source text.

Research tool, not legal advice.

## About the builder

Built by Jesh Vana, Duke University (Economics and Public Policy). In high school I lobbied Tennessee legislators for education funding and wanted a faster way to read the rules that come out of policy fights.

[LinkedIn](https://www.linkedin.com/in/YOUR-LINKEDIN) · [Email](mailto:YOUR-EMAIL@example.com) <!-- TODO: replace both placeholders -->

<!-- TODO: add a screenshot. Save it as docs/screenshot.png and remove this comment. -->
![RuleChange screenshot](docs/screenshot.png)

## How it works

1. **Load a rule.** Paste the text, or paste a Federal Register link and the app downloads it. For long rules, the app keeps the key sections (summary, dates, final action, costs) and, if you choose, the regulatory text.
2. **Analyze.** Gemini reads only that text and returns claims about who is affected, what is required or changing, deadlines, penalties, and costs and savings. Each claim comes with an exact quote.
3. **Verify.** Code, not the AI, checks that every quote appears word for word in the source text. Any quote it can't find is marked **Quote not verified**. Verified means the quote exists in the source, not that the AI interpreted it correctly.

You can also try two saved examples on the live app without using any AI calls. The app allows 15 Gemini calls per day across all visitors.

**Built with:** Python, Streamlit, Gemini 3.5 Flash Lite, Federal Register API, pytest.

## Tested on real rules

Tested on 5 unseen Federal Register rules: all 11 effective and compliance dates were correct, and quotes are verified by code on every result.

| Rule | Dates | Doc type | Notes |
|---|---|---|---|
| FDA uniform compliance date ([2026-24517](https://www.federalregister.gov/d/2026-24517)) | Correct | Final action ✓ | |
| HIPAA privacy ([2026-23429](https://www.federalregister.gov/d/2026-23429)) | Correct | Final rule ✓ | |
| EPA facility response plans ([2026-20849](https://www.federalregister.gov/d/2026-20849)) | Correct | Final rule ✓ | |
| CBP foreign importers ([2026-22735](https://www.federalregister.gov/d/2026-22735)) | Correct | Interim final rule ✗ | Labeled as a final rule |
| FCC call consent ([2026-21821](https://www.federalregister.gov/d/2026-21821)) | Correct | Final rule ✓ | |

Misses across the 5 rules:

- One interim final rule was labeled as a final rule (CBP, above).
- One compliance date had the right date but the wrong label.
- One old value was reversed (old and new swapped).

In testing, the quote checker flagged a $156M savings figure the AI invented.

**Known limits**

- It can mislabel the document type (for example, final vs. proposed).
- It explains only the document you give it. It does not check whether a newer version of the rule exists.

## Run it locally

Requires Python 3.9 or newer and a Gemini API key (you can create one at [Google AI Studio](https://aistudio.google.com/apikey)).

```bash
git clone https://github.com/JeshwantVana/RuleChange.git
cd RuleChange
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Create `.streamlit/secrets.toml` with your key:

```toml
GEMINI_API_KEY = "your-gemini-api-key"
```

This file is listed in `.gitignore`. Never commit or share your key.

Start the app:

```bash
.venv/bin/python -m streamlit run app.py
```

Then open the local URL that Streamlit prints, usually http://localhost:8501.

## Tests

Run the unit tests. They use a mocked Gemini, so they make no API calls:

```bash
.venv/bin/python -m pytest
```

Check the 10 sample rules against the live Gemini API (this uses your key):

```bash
.venv/bin/python tests/run_real_samples.py
```

The model name is set as `MODEL` in `analyze.py`.
