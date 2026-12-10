# Pehla Kadam form — hybrid version (edit personal answers before submitting)

## Workflow
I implemented a reproducible Python-first support triage tool with a Groq fallback. Priority rules handle clear cases; ambiguous cases can use a Groq-hosted model constrained to the eight policy intents. All outputs pass validation, and uncertain/disputed decisions appear in a human-review queue. I prepared ten replies from reviewed policy-based templates. They are drafts, not messages sent to customers.

**Honest execution statement:** I generated my submitted 200-row sheet in OFFLINE mode; all 200 matched rules, and NO real Groq API calls were made. I implemented the cloud fallback and tested it with injected mock responses, but did not measure its accuracy on a live Groq run. Don't call this an LLM-generated sheet.

## Costs / 1,000 messages
The executed local rule workflow used **$0 in incremental LLM/API usage** for 1,000 extrapolated classifications (0 API requests × provider token cost = $0). A hybrid scenario with 10% of messages needing cloud classification and assumed 650 prompt and 60 completion tokens per call costs approximately **$0.006675 / 1,000 messages in Groq inference fees** at published GPT-OSS-20B rates. This estimate is not actual measured hybrid usage. It excludes hosting, review, WhatsApp/CRM and storage costs. See `cost_calculator.py` for full calculation.

## Exact prompts
The running classifier uses deterministic regex and priority rules in `classify_support.py` and `hybrid_triage.py`. The **optional** Groq system prompt is fully disclosed in `prompts/classifier_system.txt`; the user message is JSON containing `untrusted_message` and `rule_candidates`. Model responses must follow JSON schema with keys `intent`, `confidence`, and `reason` and one of the eight allowed intent values. No prompt was actually sent to Groq for the supplied offline sheet.

## What broke / what was discarded
The original rule engine confused some "after certificate, will companies call?" messages with certificate requests. I updated precedence to route job-outcome questions correctly and tested that case. The new hybrid implementation initially flagged a Hinglish "7 din" refund reply because a validator only recognized English "7 days"; I updated the validator and reran tests. The first human-override test also exposed a bug preventing overrides on unmatched messages, which I fixed. The first Google Sheets import mechanism didn't accept a local file path, so I used native Google Sheets writes. I did not auto-generate 200 replies because the task asked for only ten, and I did not build real WhatsApp sending/opt-out infrastructure.

## Trade-offs and limitations
Regex is deterministic but brittle to previously unseen phrasing and overlapping questions. Groq fallback is implemented but **not verified live or against gold labels**; its self-rated confidence isn't calibrated. AI verification may cost money, require consent, and occasionally disagree with rules. STOP requests should only be confirmed as unsubscribed after the actual opt-out state is changed in a real WhatsApp/CRM system. This exercise does not perform that mutation. No hidden test accuracy claimed.

## Personal details to verify
- Joining: Immediately available, subject to offer and joining formalities; confirm a specific joining date if requested.
- Commute: Willing to relocate to Pune for an in-office Baner role; actual commute depends on accommodation.
- 12-month goal: Deliver reliable AI-enabled automations end to end: triage quality, labeled evaluation, human-in-the-loop approvals, production integrations and monitoring.
- Expected CTC: Enter only an amount you actually accept; previous discussions considered approximately ₹6.6 LPA for junior roles, but **this isn't confirmed for this role**.

## Form
Submit by **10 December 2026, 11:59 p.m. IST** at https://app.youform.com/forms/zp9defmm?track=ai. Before submitting, make spreadsheet and code links accessible to the reviewers; verify in an incognito browser window.
