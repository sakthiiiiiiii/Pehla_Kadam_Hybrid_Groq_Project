import csv
import json
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hybrid_triage import (rule_route, run, policy_errors, read_csv, GroqClassifier,
                          INTENTS, DEFAULT_MODEL)
from classify_support import DRAFTS, EXPECTED_DRAFT_INTENTS

class FakeGroq:
    def __init__(self, result_intent=None, confidence=.93):
        self.calls=[]
        self.result_intent=result_intent
        self.confidence=confidence
    def classify(self, message, hints):
        self.calls.append((message,hints))
        # default choose rule priority, using simulated LLM response
        return {"intent": self.result_intent or hints[0], "confidence": self.confidence,
                "reason": "Mock decision", "usage": {"prompt_tokens": 600, "completion_tokens": 40}}

class TestHybrid(unittest.TestCase):
    def test_rules_opt_out_override(self):
        self.assertEqual(rule_route("STOP messaging me; payment still failed").label,"stop_messages")
        self.assertFalse(rule_route("STOP messaging me; payment still failed").ambiguous)
    def test_rules_payment_access(self):
        self.assertEqual(rule_route("paisa kat gaya but course nahi khula asap").label, "payment_failed")
        self.assertEqual(rule_route("Module 3 locked even after payment").label, "course_access")
    def test_rules_job_certificate(self):
        self.assertEqual(rule_route("After certificate will companies call me?").label,"job_guarantee_question")
    def test_ambiguous_new_text_needs_model(self):
        r=rule_route("I cannot login and I also want to know the course price")
        self.assertTrue(r.ambiguous)
        self.assertGreaterEqual(len(r.candidates), 2)
    def test_all_templates_policy(self):
        self.assertEqual(len(DRAFTS),10)
        for mid,reply in DRAFTS.items():
            self.assertEqual(policy_errors("", EXPECTED_DRAFT_INTENTS[mid], reply),[],mid)
    def test_all_200_offline_and_no_groq_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            stats=run(ROOT/"support_messages_200.csv", Path(tmp))
            self.assertEqual(stats["total_messages"],200)
            self.assertEqual(stats["draft_reply_count"],10)
            self.assertEqual(stats["groq_requests_attempted"],0)
            with open(Path(tmp)/"support_triage.csv", encoding="utf-8-sig",newline="") as f:
                data=list(csv.DictReader(f))
            self.assertEqual(len({r["message_id"] for r in data}),200)
            self.assertEqual({r["intent"] for r in data},set(INTENTS))
            self.assertEqual(set(data[0]),{"message_id","intent","draft_reply"})
    def test_mock_groq_ambiguous_and_token_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"in.csv"
            path.write_text("message_id,message\nM999,I cannot login and also want course price\n",encoding="utf-8")
            fake=FakeGroq(result_intent="login_issue")
            stats=run(path,Path(tmp)/"out",mode="groq",allow_cloud=True,llm_client=fake)
            self.assertEqual(stats["groq_requests_attempted"],1)
            self.assertEqual(stats["groq_prompt_tokens_reported"],600)
            self.assertEqual(stats["groq_completion_tokens_reported"],40)
            self.assertEqual(stats["review_queue_size"],1)
            self.assertEqual(len(fake.calls),1)
    def test_budgeted_groq_rule_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake=FakeGroq()
            stats=run(ROOT/"support_messages_200.csv",Path(tmp),mode="groq",allow_cloud=True,
                      llm_client=fake,llm_verify_sample=7)
            self.assertEqual(stats["groq_requests_attempted"],7)
            self.assertEqual(len(fake.calls),7)
            self.assertEqual(stats["total_messages"],200)
    def test_model_disagreement_human_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"in.csv"
            path.write_text("message_id,message\nM999,What is the price of this course\n",encoding="utf-8")
            fake=FakeGroq(result_intent="refund_request")
            stats=run(path,Path(tmp)/"out",mode="groq",allow_cloud=True,llm_client=fake,llm_verify_sample=1)
            self.assertEqual(stats["review_queue_size"],1)
    def test_no_cloud_without_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,"explicitly approved"):
                run(ROOT/"support_messages_200.csv",Path(tmp),mode="groq")
    def test_unknown_offline_does_not_make_up_intent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"in.csv"
            path.write_text("message_id,message\nM999,Nothing to do with a course\n",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"Unclassified"):
                run(path,Path(tmp)/"out")
    def test_human_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"in.csv"
            path.write_text("message_id,message\nM999,Nothing to do with a course\n",encoding="utf-8")
            over=Path(tmp)/"over.csv"
            over.write_text("message_id,intent\nM999,course_access\n",encoding="utf-8")
            stats=run(path,Path(tmp)/"out",overrides_path=over)
            self.assertEqual(stats["total_messages"],1)
    def test_does_not_consume_groq_on_no_ambiguity(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake=FakeGroq()
            stats=run(ROOT/"support_messages_200.csv",Path(tmp),mode="groq",allow_cloud=True,llm_client=fake)
            self.assertEqual(stats["groq_requests_attempted"],0)
            self.assertEqual(len(fake.calls),0)

if __name__ == "__main__":unittest.main()
