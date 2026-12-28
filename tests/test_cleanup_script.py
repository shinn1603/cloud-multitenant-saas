"""Local unit tests for Week 4 full cleanup script safety and Cost Explorer summary helper."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from cost_summary import aggregate_ce_by_service, render_cost_summary_md  # noqa: E402


class Week4CleanupAndCostTests(unittest.TestCase):
    def test_week4_cleanup_script_guards_and_delete_order(self) -> None:
        text = (SCRIPTS_DIR / "week4_cleanup.sh").read_text(encoding="utf-8")
        self.assertIn("set -Eeuo pipefail", text)
        self.assertIn('export AWS_PAGER=""', text)
        self.assertIn("--dry-run", text)
        self.assertIn("us-east-1", text)
        self.assertIn("us-west-2", text)
        self.assertIn("week1_cleanup.sh", text)

        # Must unlink UsagePlan keys & apiStages before deleting Usage Plans & REST API
        idx_cfn = text.index("aws cloudformation delete-stack")
        idx_up_key = text.index("aws apigateway delete-usage-plan-key")
        idx_up_stage = text.index("op=remove,path=/apiStages")
        idx_up_del = text.index("aws apigateway delete-usage-plan ")
        idx_api_del = text.index("aws apigateway delete-rest-api")
        self.assertLess(idx_cfn, idx_up_key)
        self.assertLess(idx_up_key, idx_up_stage)
        self.assertLess(idx_up_stage, idx_up_del)
        self.assertLess(idx_up_del, idx_api_del)

    def test_aggregate_ce_by_service_and_markdown_table(self) -> None:
        sample = {
            "ResultsByTime": [
                {
                    "Groups": [
                        {"Keys": ["Amazon DynamoDB"], "Metrics": {"UnblendedCost": {"Amount": "0.0002"}}},
                        {"Keys": ["Amazon API Gateway"], "Metrics": {"UnblendedCost": {"Amount": "0.0010"}}},
                        {"Keys": ["AWS Lambda"], "Metrics": {"UnblendedCost": {"Amount": "0"}}},
                    ]
                },
                {
                    "Groups": [
                        {"Keys": ["Amazon DynamoDB"], "Metrics": {"UnblendedCost": {"Amount": "0.0003"}}},
                    ]
                },
            ]
        }
        rows = aggregate_ce_by_service(sample)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["service"], "Amazon API Gateway")
        self.assertAlmostEqual(rows[1]["usd"], 0.0005, places=6)

        md = render_cost_summary_md(
            rows,
            account_id="010516407829",
            start_date="2026-12-01",
            end_date="2026-12-29",
        )
        table_lines = [l for l in md.splitlines() if l.startswith("|")]
        self.assertEqual({l.count("|") for l in table_lines}, {3})

    def test_cost_summary_handles_learner_lab_access_denied_note(self) -> None:
        md = render_cost_summary_md(
            [],
            account_id="010516407829",
            start_date="2026-12-01",
            end_date="2026-12-29",
            note="Cost Explorer API unavailable in Learner Lab (AccessDeniedException)",
        )
        self.assertIn("AccessDeniedException", md)
        table_lines = [l for l in md.splitlines() if l.startswith("|")]
        self.assertEqual({l.count("|") for l in table_lines}, {3})


if __name__ == "__main__":
    unittest.main()
