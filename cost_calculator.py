#!/usr/bin/env python3
"""Transparent planning estimate (not a live billing invoice)."""
import argparse

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--calls-per-1000", type=int, default=100)
parser.add_argument("--input-tokens-per-call", type=int, default=650)
parser.add_argument("--output-tokens-per-call", type=int, default=60)
parser.add_argument("--input-usd-per-1m", type=float, default=0.075)
parser.add_argument("--output-usd-per-1m", type=float, default=0.30)
args = parser.parse_args()

prompt_tokens = args.calls_per_1000 * args.input_tokens_per_call
completion_tokens = args.calls_per_1000 * args.output_tokens_per_call
price = (prompt_tokens * args.input_usd_per_1m + completion_tokens * args.output_usd_per_1m) / 1_000_000
print(f"Assumed Groq calls per 1,000 messages: {args.calls_per_1000}")
print(f"Assumed input tokens: {prompt_tokens:,}, completion tokens: {completion_tokens:,}")
print(f"Estimated LLM token price / 1,000 messages: ${price:.6f}")
print("Not an actual invoice. Add hosting, WhatsApp/CRM, Google Workspace and human review costs.")
