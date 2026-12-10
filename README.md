# Pehla Kadam — Hybrid Support Inbox Automation (Python + optional Groq)

**Ready to run locally.** This project completes the hiring assignment's eight-intent classification and ten policy-based draft replies. The optional Groq path addresses ambiguous messages and can verify a small sample of rule decisions; humans review uncertain/disputed cases. It does **not** send WhatsApp replies or execute an unsubscribe action.

## Files

- `hybrid_triage.py` — main rules → optional Groq → policy validation → review queue workflow
- `classify_support.py` — original 100%-offline baseline and reviewed ten draft replies
- `prompts/classifier_system.txt` — **exact runtime Groq system prompt**
- `support_messages_200.csv`, `reply_policy.txt` — fictional source inputs
- `output/support_triage.csv` — **submission**: `message_id,intent,draft_reply`, 200 rows, 10 drafted replies
- `output/Pehla_Kadam_Hybrid_Triage.xlsx` — downloadable workbook (first tab matches required columns)
- `output/audit_internal.csv` — how each label was chosen; for internal review, not submission
- `output/review_queue.csv` — ambiguous or conflicting cases; empty for this offline run
- `output/run_report.json` — execution statistics and tokens if Groq called
- `tests/test_hybrid.py` — real offline and **mock Groq** tests
- `cost_calculator.py` — documented estimate, with adjustable assumptions
- `human_overrides.example.csv` — optional human corrections (use only with real approved decisions)
- `.env.example` — placeholder credentials; do not publish `.env`
- `SUBMISSION_HYBRID.md` — answers and limitations for the hiring form

## Run without an API key (verified)

Requires Python 3.10+ (standard library only).

```powershell
python hybrid_triage.py --mode offline
python -m unittest discover -s tests -v
python cost_calculator.py
```

The supplied 200 messages were all confidently categorized by existing specific rules, so **the offline production-of-submission run made zero Groq calls**. Hidden-label accuracy has not been measured. This output matches the original rule-based reference sheet; it should not be described as "AI-classified".

## Run hybrid with Groq (live integration: NOT tested here)

1. Obtain a new Groq key from https://console.groq.com/keys (not an OpenAI key). Do not reuse or publish exposed keys.
2. Copy `.env.example` to `.env`, add your own key, and leave `.env` uncommitted. Alternatively set `GROQ_API_KEY` as an environment variable.
3. Only if you have permission to send these **fictional** messages to a cloud service, run:

```powershell
python hybrid_triage.py --mode groq --allow-cloud --llm-verify-sample 20
```

It sends unresolved messages plus 20 budgeted rule-verification samples to Groq. `--llm-verify-sample 0` (the default) sends only unresolved messages. For a brand-new multi-intent example, add it to a separate CSV with `message_id,message` and pass `--input`.

The default `GROQ_MODEL=openai/gpt-oss-20b` refers to **a model hosted by Groq**; you do not need an OpenAI API key. Groq deprecated `llama-3.3-70b-versatile` for free/developer tiers in August 2026. Official docs: https://console.groq.com/docs/deprecations and https://console.groq.com/docs/models

Groq response is validated against a JSON schema of eight allowed intents; model disagreement routes to `output/review_queue.csv`. The confidence is **self-reported, not calibrated**. No automatic publishing or sending of disputed replies; all replies are reviewed fixed templates. An invalid LLM response or a temporary network outage falls back to the rule if available **and flags review**; an entirely unknown message without an LLM answer or human override fails closed rather than inventing a label.

## Review and human correction

`output/review_queue.csv` contains the flagged messages and their reasons. If a reviewer has determined a better intent, create `human_overrides.csv` with header `message_id,intent`, then rerun:

```powershell
python hybrid_triage.py --mode offline --overrides human_overrides.csv
```

For the hiring dataset, preserve ten drafts with their matching intent. An override or Groq disagreement on one of the 10 selected messages may remove the corresponding draft; check `draft_reply_count` before submitting.

## Reasoning / precedence

1. Explicit STOP/unsubscribe is always first. Confirm only after actual opt-out in a live system.
2. Explicit refund request wins over incidental payment mentions.
3. Failed payment + amount debited is `payment_failed`, even when course also isn't accessible.
4. Placement/callback after completing a certificate is `job_guarantee_question`.
5. Pure course/module locked issues are `course_access`, not a failed payment.
6. Other overlapping/unmatched messages are sent to Groq when enabled, and/or human review.

## Cost per 1,000 messages

**Actual offline batch:** `$0.00` in model API charges, because 0 calls were made. Hosting, electricity, messaging, manual handling, and storage were not included.

**Hybrid planning scenario, NOT measured:** assuming 10% of messages call Groq (100 of 1,000), each call consumes *650 input + 60 output tokens*, using Groq's published GPT-OSS-20B on-demand prices **$0.075 per 1M input tokens and $0.30 per 1M output tokens** (checked December 2026):

`100 × 650 × (0.075 / 1,000,000) + 100 × 60 × (0.30 / 1,000,000) = $0.006675 per 1,000 messages in LLM token fees.`

This is only an illustration, **not** a measurement of expected real calls or actual token usage. In live mode, `output/run_report.json` records API request count and reported tokens so you can replace assumptions with measured values. Verify current prices at https://console.groq.com/docs/models before using this estimate later. Free-tier limits/credits may reduce a particular account's billed amount; don't assume unlimited free access.

## What was and wasn't tested

- **Implemented and executed:** 200 unique messages, eight valid intents, 10 under-60-word policy-based drafts, CSV output, audit trail, review queue, the classifier's rule path; unit tests and injected fake Groq result handling.
- **Not executed:** real Groq API call (no user key used here), improvement against gold labels, sending WhatsApp messages, live opt-out mutation, Google Sheets automatic syncing, full production scale/latency/privacy compliance.
- **Privacy:** the default run is offline; the live Groq option requires explicit `--allow-cloud`. Use only fictional/authorized text. Never put API keys in the repository.

## Submission

Use `output/support_triage.csv` or the first tab of the workbook and include `hybrid_triage.py`, `classify_support.py`, prompt file, and original test inputs as a public code link. The workflow creates **local files**; it does not directly update Google Sheets. The Google Sheet supplied with this task was created and populated separately; a new hybrid live run must be uploaded to update a sheet. Share permissions may need to be set manually.
