"""Local unit tests for per-tenant cost aggregation and Markdown report formatting."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from cost_report import calculate_tenant_costs, render_markdown_report  # noqa: E402


class CostReportTests(unittest.TestCase):
    def test_calculate_tenant_costs_and_sorting(self) -> None:
        raw_rows = [
            [
                {"field": "tenant_id", "value": "acme"},
                {"field": "plan", "value": "FREE"},
                {"field": "requests", "value": "100"},
                {"field": "errors_4xx", "value": "12"},
                {"field": "security_events", "value": "4"},
                {"field": "total_duration_ms", "value": "2000"},
                {"field": "avg_memory_mb", "value": "256"},
                {"field": "total_rcu", "value": "80"},
                {"field": "total_wcu", "value": "10"},
            ],
            [
                {"field": "tenant_id", "value": "beta"},
                {"field": "plan", "value": "PRO"},
                {"field": "requests", "value": "1000"},
                {"field": "errors_4xx", "value": "2"},
                {"field": "security_events", "value": "1"},
                {"field": "total_duration_ms", "value": "40000"},
                {"field": "avg_memory_mb", "value": "256"},
                {"field": "total_rcu", "value": "500"},
                {"field": "total_wcu", "value": "200"},
            ],
            # Row with empty tenant_id should be ignored safely
            [{"field": "tenant_id", "value": ""}, {"field": "requests", "value": "99"}],
        ]
        records = calculate_tenant_costs(raw_rows)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["tenant_id"], "beta")
        self.assertEqual(records[1]["tenant_id"], "acme")

        beta = records[0]
        self.assertAlmostEqual(beta["gb_seconds"], 10.0, places=6)
        self.assertAlmostEqual(beta["apigw_usd"], 0.0035, places=6)
        self.assertAlmostEqual(beta["dynamodb_usd"], 0.000375, places=6)
        self.assertGreater(beta["total_usd"], records[1]["total_usd"])

    def test_markdown_table_columns_match_across_rows(self) -> None:
        records = calculate_tenant_costs(
            [
                [
                    {"field": "tenant_id", "value": "acme"},
                    {"field": "plan", "value": "FREE"},
                    {"field": "requests", "value": "15"},
                    {"field": "errors_4xx", "value": "6"},
                    {"field": "security_events", "value": "4"},
                    {"field": "total_duration_ms", "value": "350"},
                    {"field": "avg_memory_mb", "value": "256"},
                    {"field": "total_rcu", "value": "12"},
                    {"field": "total_wcu", "value": "5"},
                ]
            ]
        )
        md = render_markdown_report(
            records,
            account_id="010516407829",
            region="us-east-1",
            log_group="/aws/lambda/MultiTenantSaaS-CFN-ItemsFunction",
            hours=168,
            generated_at="2026-12-22 10:20:00 +0700",
        )
        table_lines = [line for line in md.splitlines() if line.startswith("|")]
        pipe_counts = {line.count("|") for line in table_lines}
        self.assertEqual(pipe_counts, {14}, f"Inconsistent Markdown table columns: {pipe_counts}")

    def test_empty_results_render_clean_placeholder(self) -> None:
        md = render_markdown_report(
            [],
            account_id="010516407829",
            region="us-east-1",
            log_group="/aws/lambda/test",
            hours=24,
            generated_at="2026-12-22 10:20:00 +0700",
        )
        self.assertIn("*(no data)*", md)
        table_lines = [line for line in md.splitlines() if line.startswith("|")]
        self.assertEqual({line.count("|") for line in table_lines}, {14})


if __name__ == "__main__":
    unittest.main()
