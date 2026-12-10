#!/usr/bin/env python3
"""Hybrid support inbox triage: rules first, optional Groq for ambiguous cases.

NO messages are automatically sent. Default is fully offline; --mode groq requires
--allow-cloud and GROQ_API_KEY. Output has exactly the three requested columns.
"""
from __future__ import annotations
import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Any

from classify_support import INTENTS, COMPILED, DRAFTS, EXPECTED_DRAFT_INTENTS, validate_reply, normalize, classify

HERE = Path(__file__).resolve().parent
PROMPT_PATH = HERE / "prompts" / "classifier_system.txt"
API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-20b"  # Groq-hosted model; no OpenAI API key required
# Published developer pricing for Groq GPT-OSS-20B at the time of drafting; verify later.
DEFAULT_INPUT_USD_PER_1M = 0.075
DEFAULT_OUTPUT_USD_PER_1M = 0.30


@dataclass(frozen=True)
class RuleResult:
    label: str | None
    candidates: tuple[str, ...]
    matches: tuple[str, ...]
    ambiguous: bool
    reason: str


def rule_route(message: str) -> RuleResult:
    """Rules are preliminary, not a calibrated confidence score."""
    t = normalize(message)
    hit = [(intent, pat.pattern) for intent, pats in COMPILED.items() for pat in pats if pat.search(t)]
    candidates = tuple(dict.fromkeys(intent for intent, _ in hit))
    signals = tuple(pat for _, pat in hit)
    if not candidates:
        return RuleResult(None, (), (), True, "no_rule_matched")
    if candidates[0] == "stop_messages" and re.search(r"\b(?:stop|unsubscribe)\b|mat bhejo|remove my number", t):
        # For opt-out messages, downstream system still must update actual subscription state.
        return RuleResult("stop_messages", candidates, signals, False, "explicit_opt_out")
    if len(candidates) == 1:
        return RuleResult(candidates[0], candidates, signals, False, "single_rule_intent")
    if candidates[0] == "refund_request" and re.search(r"\brefund\b|return my money|cancel my order|galti se buy", t):
        return RuleResult("refund_request", candidates, signals, False, "explicit_refund_request")
    if candidates[0] == "payment_failed" and re.search(r"paisa kat gaya|money debited|amount (?:gone|deducted)|transaction failed|payment failed", t):
        return RuleResult("payment_failed", candidates, signals, False, "failed_payment_over_access")
    if candidates[0] == "job_guarantee_question" and re.search(r"job|placement|companies call|internship", t):
        return RuleResult("job_guarantee_question", candidates, signals, False, "job_outcome_over_certificate")
    # Multiple independent signals without a known strong tie-break need LLM/human review.
    return RuleResult(candidates[0], candidates, signals, True, "overlapping_intents")


def load_key_from_env() -> str:
    """Use environment or .env without external dependencies; NEVER echo/store key."""
    if os.environ.get("GROQ_API_KEY"):
        return os.environ["GROQ_API_KEY"]
    path = HERE / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("GROQ_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"\'')
    return ""


class GroqClassifier:
    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, timeout: int = 30):
        if not api_key or api_key.startswith("your_"):
            raise ValueError("Missing GROQ_API_KEY; use --mode offline or configure a new Groq key")
        self.key = api_key
        self.model = model
        self.timeout = timeout
        self.prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def classify(self, message: str, hints: tuple[str, ...]) -> dict:
        schema = {
            "type": "object",
            "properties": {
                "intent": {"type": "string", "enum": list(INTENTS)},
                "confidence": {"type": "number"},
                "reason": {"type": "string"},
            },
            "required": ["intent", "confidence", "reason"],
            "additionalProperties": False,
        }
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "max_completion_tokens": 300,
            "messages": [
                {"role": "system", "content": self.prompt},
                {"role": "user", "content": json.dumps({"untrusted_message": message, "rule_candidates": hints}, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "support_intent", "strict": True, "schema": schema,
            }},
        }
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(API_URL, data=data, method="POST", headers={
            "Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
        })
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                response = json.load(resp)
        except urllib.error.HTTPError as err:
            raise RuntimeError(f"Groq HTTP {err.code}; verify model access, rate limits and key") from None
        except (OSError, ValueError) as err:
            raise RuntimeError(f"Groq request failed: {type(err).__name__}") from None
        try:
            result = json.loads(response["choices"][0]["message"]["content"])
            if result["intent"] not in INTENTS:
                raise ValueError("Invalid label from LLM")
            confidence = float(result["confidence"])
            if not 0 <= confidence <= 1:
                raise ValueError("Confidence outside [0,1]")
            return {"intent": result["intent"], "confidence": confidence,
                    "reason": str(result["reason"])[:160],
                    "usage": response.get("usage", {})}
        except (ValueError, KeyError, TypeError, IndexError) as err:
            raise RuntimeError(f"Invalid Groq response: {type(err).__name__}") from None


def policy_errors(message: str, intent: str, reply: str) -> list[str]:
    """Conservative lexical checks for selected policy rules; human approval still needed."""
    try:
        validate_reply(reply)
    except ValueError as err:
        return [str(err)]
    text = reply.lower()
    errors = []
    if intent == "stop_messages":
        if len(reply.splitlines()) != 1 or len(reply.split()) > 20 or not re.search(r"unsubscrib|messages se unsubscribe|opt.out", text):
            errors.append("opt_out_must_be_one_line_confirmation_only")
    elif intent == "payment_failed":
        if not re.search(r"5\s*[–-]\s*7\s*working days", text):
            errors.append("missing_5_to_7_working_days")
        if not re.search(r"upi transaction id", text):
            errors.append("missing_upi_transaction_id")
        if re.search(r"instant refund (?:is |will be )?(?:guaranteed|available)|refund (?:right away|immediately)", text):
            errors.append("instant_refund_promise")
    elif intent == "refund_request":
        if not (re.search(r"7\s*(?:days|din)", text) and re.search(r"30%", text)
                and re.search(r"course switch", text)):
            errors.append("refund_eligibility_or_switch_missing")
    elif intent == "certificate_not_received":
        if not re.search(r"24 hours", text):
            errors.append("missing_certificate_24h")
        if "name" in text and "correction" in text and not re.search(r"48 hours", text):
            errors.append("missing_name_correction_48h")
    elif intent == "job_guarantee_question":
        if not all(word in text for word in ("skills", "certificate", "practice")):
            errors.append("course_benefits_missing")
        if re.search(r"(?:guaranteed|definite|pakka|sure) (?:job|placement|internship)", text):
            errors.append("job_guarantee_promise")
    elif intent == "price_question":
        if not ("249" in text and "1,499" in text and re.search(r"(?:emi).*?(?:not available|nahi)|(?:no emi)", text)):
            errors.append("prices_or_emi_incomplete")
        if not re.search(r"(?:discount codes? .*?(?:not|nahi)|no discount)", text):
            errors.append("discount_policy_missing")
    return errors


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not {"message_id", "message"}.issubset(reader.fieldnames or []):
            raise ValueError("CSV must contain message_id and message columns")
        rows = list(reader)
    if not rows or any(not r["message_id"].strip() or not r["message"].strip() for r in rows):
        raise ValueError("Empty messages or IDs")
    if len({r["message_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate message ID")
    return rows


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def run(input_path: Path, output_dir: Path, mode: str = "offline", allow_cloud: bool = False,
        llm_client: Any = None, overrides_path: Path | None = None,
        min_llm_confidence: float = .75, model: str = DEFAULT_MODEL,
        llm_verify_sample: int = 0) -> dict:
    if llm_verify_sample < 0:
        raise ValueError("llm_verify_sample must be nonnegative")
    if mode not in ("offline", "groq"):
        raise ValueError("mode must be 'offline' or 'groq'")
    if mode == "groq" and not allow_cloud:
        raise ValueError("Cloud processing must be explicitly approved with --allow-cloud")
    if mode == "groq" and llm_client is None:
        llm_client = GroqClassifier(load_key_from_env(), model)
    overrides: dict[str, str] = {}
    if overrides_path and overrides_path.exists():
        with overrides_path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not {"message_id", "intent"}.issubset(reader.fieldnames or []):
                raise ValueError("Overrides CSV must contain message_id and intent")
            for row in reader:
                if row["intent"] not in INTENTS:
                    raise ValueError(f"Invalid human-reviewed intent: {row['intent']}")
                if row["message_id"] in overrides:
                    raise ValueError("Duplicate override")
                overrides[row["message_id"]] = row["intent"]
    t0 = time.perf_counter()
    records = read_csv(input_path)
    known_ids = {r["message_id"] for r in records}
    # Optional budgeted verification sample. Favor multi-signal messages and then
    # select by stable input order; use only with --mode groq --allow-cloud.
    ranked = sorted(records, key=lambda r: (-len(rule_route(r["message"]).candidates), r["message_id"]))
    verify_set = {r["message_id"] for r in ranked[:llm_verify_sample]} if mode == "groq" else set()
    if set(overrides) - known_ids:
        raise ValueError("Override contains unknown message ID")
    output, audit, review = [], [], []
    api_calls = 0
    prompt_tokens = completion_tokens = 0
    for row in records:
        msg_id, msg = row["message_id"], row["message"]
        rule = rule_route(msg)
        label = rule.label
        source = "rules"
        review_reason = []
        llm_confidence = ""
        if rule.ambiguous or msg_id in verify_set:
            if rule.ambiguous:
                review_reason.append(rule.reason)
            if mode == "groq":
                try:
                    api_calls += 1
                    result = llm_client.classify(msg, rule.candidates)
                    label = result["intent"]
                    llm_confidence = float(result["confidence"])
                    source = "groq" if rule.ambiguous else "groq_rule_verification"
                    if not rule.ambiguous and result["intent"] != rule.label:
                        review_reason.append("groq_disagrees_with_rule")
                    usage = result.get("usage", {})
                    prompt_tokens += int(usage.get("prompt_tokens", 0))
                    completion_tokens += int(usage.get("completion_tokens", 0))
                    if llm_confidence < min_llm_confidence:
                        review_reason.append("low_llm_self_confidence")
                    # Review ambiguous cases, even if LLM gives high confidence.
                except (ValueError, RuntimeError, KeyError, TypeError) as err:
                    source = "rule_fallback_after_groq_error"
                    review_reason.append("groq_failure:" + type(err).__name__)
        if label is None and msg_id not in overrides:
            # An unknown message needs human input. No silent invented label.
            raise ValueError(f"Unclassified message {msg_id}: add a human override first")
        if msg_id in overrides:
            if label != overrides[msg_id]:
                review_reason.append("human_corrected")
            label, source = overrides[msg_id], "human_override"
            # Human override resolves the review flag for final output.
            review_reason = []
        reply = DRAFTS.get(msg_id, "")
        if reply and EXPECTED_DRAFT_INTENTS[msg_id] != label:
            reply = ""  # Never attach wrong-intent template to a message.
            review_reason.append("draft_intent_mismatch")
        if reply:
            violations = policy_errors(msg, label, reply)
            if violations:
                reply = ""
                review_reason.extend("policy:" + v for v in violations)
        output.append({"message_id": msg_id, "intent": label, "draft_reply": reply})
        audit.append({"message_id": msg_id, "message": msg, "intent": label,
                      "route": source, "rule_candidates": ";".join(rule.candidates),
                      "rule_reason": rule.reason, "llm_confidence_uncalibrated": llm_confidence,
                      "review_required": "yes" if review_reason else "no",
                      "review_reason": ";".join(review_reason)})
        if review_reason:
            review.append(audit[-1])
    write_csv(output_dir / "support_triage.csv", ["message_id", "intent", "draft_reply"], output)
    write_csv(output_dir / "audit_internal.csv", ["message_id", "message", "intent", "route",
               "rule_candidates", "rule_reason", "llm_confidence_uncalibrated", "review_required", "review_reason"], audit)
    write_csv(output_dir / "review_queue.csv", ["message_id", "message", "intent", "route",
               "rule_candidates", "rule_reason", "llm_confidence_uncalibrated", "review_required", "review_reason"], review)
    stats = {
        "run_mode": mode, "total_messages": len(output),
        "draft_reply_count": sum(bool(r["draft_reply"]) for r in output),
        "review_queue_size": len(review), "groq_requests_attempted": api_calls,
        "groq_prompt_tokens_reported": prompt_tokens, "groq_completion_tokens_reported": completion_tokens,
        "groq_model": model if mode == "groq" else "not_called",
        "source_counts": dict(Counter(r["route"] for r in audit)),
        "llm_verify_sample_requested": llm_verify_sample,
        "intent_counts": dict(Counter(r["intent"] for r in output)),
        "runtime_seconds": round(time.perf_counter() - t0, 4),
        "measured_cost_usd_from_reported_usage": round((prompt_tokens * DEFAULT_INPUT_USD_PER_1M + completion_tokens * DEFAULT_OUTPUT_USD_PER_1M)/1_000_000, 8),
        "pricing_usd_per_1m_input": DEFAULT_INPUT_USD_PER_1M,
        "pricing_usd_per_1m_output": DEFAULT_OUTPUT_USD_PER_1M,
        "accuracy_against_gold": "unmeasured: no gold labels supplied",
        "note": "In offline mode, all results are rule-based; no Groq API calls made. Groq usage in other modes requires a live key and consent."
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "run_report.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=HERE / "support_messages_200.csv")
    parser.add_argument("--output-dir", type=Path, default=HERE / "output")
    parser.add_argument("--mode", choices=("offline", "groq"), default="offline")
    parser.add_argument("--allow-cloud", action="store_true", help="Explicitly permit sending ambiguous messages to Groq")
    parser.add_argument("--model", default=os.environ.get("GROQ_MODEL", DEFAULT_MODEL))
    parser.add_argument("--overrides", type=Path, default=None, help="CSV with message_id,intent human corrections")
    parser.add_argument("--llm-verify-sample", type=int, default=0, help="In Groq mode, use Groq to audit N sampled rule assignments")
    args = parser.parse_args()
    try:
        stats = run(args.input, args.output_dir, args.mode, args.allow_cloud, overrides_path=args.overrides, model=args.model,
                    llm_verify_sample=args.llm_verify_sample)
    except (OSError, ValueError, RuntimeError) as err:
        parser.exit(2, f"FAILED: {err}\n")
    print(json.dumps(stats, indent=2))

if __name__ == "__main__":
    main()
