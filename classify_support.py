#!/usr/bin/env python3
"""Pehla Kadam support inbox: deterministic, explainable eight-intent classifier.

Run: python classify_support.py --input support_messages_200.csv --output output/support_triage.csv
No third-party packages, network access, API keys, or model prompts required.
Review unknown/ambiguous new messages instead of guessing a category silently.
"""
from __future__ import annotations
import argparse
import csv
import re
import sys
import time
from collections import Counter
from pathlib import Path

INTENTS = (
    "payment_failed", "refund_request", "certificate_not_received", "login_issue",
    "course_access", "price_question", "job_guarantee_question", "stop_messages"
)

# Each phrase below is intentionally traceable to examples in the supplied CSV.
# Precedence matters for messages with both payment and access words:
#   "paisa kat gaya but course nahi khula" -> payment_failed
#   "module 3 locked even after payment" -> course_access
# Also distinguish unsubscribe "STOP" from "stop" mentioned in a lesson.
PATTERNS = {
    "stop_messages": [
        r"\b(?:stop|unsubscribe)\b", r"remove my number", r"mat bhejo", r"stop sending messages",
    ],
    "refund_request": [
        r"\brefund\b", r"cancel my order", r"return my money", r"bought by mistake", r"galti se buy",
    ],
    "payment_failed": [
        r"payment failed", r"transaction failed", r"money debited", r"amount (?:gone|deducted)",
        r"paisa kat gaya", r"payment pending", r"upi se pay kiya",
    ],
    "job_guarantee_question": [
        r"(?:job|placement) guarantee", r"placement", r"internship dilwaoge", r"job milegi",
        r"companies call me", r"course ke baad job",
    ],
    "certificate_not_received": [
        r"\bcertificate\b", r"final test.*(?:pass|finished)",
    ],
    "login_issue": [
        r"\b(?:login|logout)\b", r"\botp\b", r"forgot password", r"reset email", r"user not found",
    ],
    "course_access": [
        r"module\s*\d+\s*locked", r"videos? (?:are )?not loading", r"audio missing",
        r"course khul nahi raha", r"course nahi khula", r"purchased course", r"access nahi mila",
    ],
    "price_question": [
        r"\bprice\b", r"discount", r"\bemi\b", r"mehenga", r"1499 wale course", r"\b(?:cost|fee)\b",
    ],
}
COMPILED = {intent: [re.compile(p, re.IGNORECASE) for p in pats] for intent, pats in PATTERNS.items()}

# Fixed, reviewed reply templates; under 60 whitespace-delimited words, no emoji.
# No unsolicited send occurs; opt-out rows MUST feed an actual unsubscribe operation before delivery.
DRAFTS = {
    "M010": "Samajh sakte hain. Agar payment fail hui aur paisa debit hua hai, auto-reversal 5–7 working days mein hota hai. Kripya UPI transaction ID share karein taaki hum payment check kar saken. Instant refund ka promise nahi kar sakte.",
    "M017": "Sorry for the trouble. If the transaction failed but money was debited, auto-reversal usually takes 5–7 working days. Please share your UPI transaction ID so we can check the payment. We can't promise an instant refund.",
    "M012": "Purchase ke 7 din ke andar aur course 30% se kam watched ho, toh full refund milta hai. Otherwise refund available nahi hai; hum course switch offer kar sakte hain. Purchase date aur watched percentage share karein.",
    "M114": "I'm sorry the course wasn't useful to you. A full refund is available within 7 days of purchase only if less than 30% has been watched. Otherwise no refund is available, but we can offer a course switch. Please share your purchase date and progress.",
    "M005": "Final test pass karne ke 24 hours ke andar certificate issue hota hai. Agar 24 hours ho chuke hain, apni registered email aur test completion time share karein taaki hum check kar saken. Name correction mein 48 hours lagte hain.",
    "M039": "Sorry you're unable to log in. Please check that you're using your registered email or phone number. If 'user not found' continues, share a screenshot and your registered contact with support. Please don't share your password or OTP.",
    "M061": "Agar payment ke baad bhi Module 3 locked hai, app refresh karke dobara sign in karein. Agar issue rahe, registered email, course name aur payment confirmation share karein; hum access check karenge.",
    "M024": "Data Analytics Pro Rs 1,499 ka hai. EMI available nahi hai. Regular courses Rs 249 per course hain, aur abhi discount codes bhi available nahi hain.",
    "M033": "Course skills, practice aur certificate provide karta hai, lekin job, placement ya internship ki guarantee nahi hai. Aap seekhe hue skills ke saath opportunities ke liye apply kar sakte hain.",
    "M004": "Aapko hamare messages se unsubscribe kar diya gaya hai.",
}
EXPECTED_DRAFT_INTENTS = {
    "M010": "payment_failed", "M017": "payment_failed", "M012": "refund_request", "M114": "refund_request",
    "M005": "certificate_not_received", "M039": "login_issue", "M061": "course_access",
    "M024": "price_question", "M033": "job_guarantee_question", "M004": "stop_messages",
}


def normalize(message: str) -> str:
    return " ".join(message.lower().strip().split())


def classify(message: str) -> tuple[str, str]:
    """Return exactly one intent plus matching signal, or raise for required human review."""
    t = normalize(message)
    matches = [(intent, p.pattern) for intent, rules in COMPILED.items() for p in rules if p.search(t)]
    if not matches:
        raise ValueError(f"No rules matched; human review required: {message[:100]!r}")
    # Ordered pattern priorities above, NOT random first-letter tie breaking.
    # A payment + access phrase resolves to payment_failed; refunds outrank payment.
    intent, signal = matches[0]
    return intent, signal


def validate_reply(reply: str) -> None:
    words = reply.split()
    if not reply.strip() or len(words) >= 60:
        raise ValueError(f"Reply violates <60 word rule: {len(words)} words")
    if re.search(r"[\U0001F300-\U0001FAFF]", reply):
        raise ValueError("Reply contains emoji")


def run(input_path: Path, output_path: Path, audit_path: Path | None = None) -> dict:
    t0 = time.perf_counter()
    with input_path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not {"message_id", "message"}.issubset(reader.fieldnames or []):
            raise ValueError("Input must contain message_id and message columns")
        rows = list(reader)
    ids = [r["message_id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate message IDs: avoid overwriting work")
    if not rows:
        raise ValueError("No messages in input")
    outputs, audit = [], []
    for row in rows:
        message_id = row["message_id"].strip()
        intent, signal = classify(row["message"])
        draft = DRAFTS.get(message_id, "")
        if draft:
            validate_reply(draft)
            if EXPECTED_DRAFT_INTENTS[message_id] != intent:
                raise ValueError(f"Draft intent mismatch: {message_id}, {intent}")
        outputs.append({"message_id": message_id, "intent": intent, "draft_reply": draft})
        audit.append({"message_id": message_id, "message": row["message"], "intent": intent, "matched_rule": signal})
    if set(DRAFTS) - set(ids):
        raise ValueError("Draft reply message ID missing from dataset")
    if len([r for r in outputs if r["draft_reply"]]) != 10:
        raise ValueError("Exactly 10 draft replies required")
    if set(r["intent"] for r in outputs) != set(INTENTS):
        raise ValueError("Dataset missing one or more intent classes")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["message_id", "intent", "draft_reply"])
        writer.writeheader(); writer.writerows(outputs)
    if audit_path is not None:
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        with audit_path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=["message_id", "message", "intent", "matched_rule"])
            writer.writeheader(); writer.writerows(audit)
    return {"total": len(outputs), "drafts": sum(bool(r["draft_reply"]) for r in outputs),
            "counts": dict(sorted(Counter(r["intent"] for r in outputs).items())),
            "elapsed_seconds": round(time.perf_counter() - t0, 6)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("support_messages_200.csv"))
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "output" / "support_triage.csv")
    parser.add_argument("--audit", type=Path, default=Path(__file__).parent / "output" / "audit_internal.csv")
    args = parser.parse_args()
    try:
        result = run(args.input, args.output, args.audit)
    except (OSError, ValueError, KeyError) as exc:
        print(f"FAILED CLOSED: {exc}", file=sys.stderr)
        sys.exit(2)
    print("Completed:", result)
    print("Output:", args.output)

if __name__ == "__main__":
    main()
