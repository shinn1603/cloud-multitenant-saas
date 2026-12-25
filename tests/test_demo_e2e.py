"""Local unit tests for Week 4 E2E regression helpers (tag compliance & drift detection)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from demo_e2e import check_required_tags, detect_stack_drift  # noqa: E402


class DemoE2EHelperTests(unittest.TestCase):
    def test_check_required_tags_passes_and_reports_mismatches(self) -> None:
        valid = {
            "Project": "MultiTenantSaaS",
            "Owner": "24110343",
            "Environment": "Development",
            "Extra": "Allowed",
        }
        self.assertEqual(check_required_tags(valid), [])

        missing = {"Project": "MultiTenantSaaS", "Owner": "wrong-id"}
        problems = check_required_tags(missing)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("Owner=24110343" in p for p in problems))
        self.assertTrue(any("Environment=Development" in p for p in problems))

    def test_detect_stack_drift_in_sync(self) -> None:
        fake_cfn = MagicMock()
        fake_cfn.detect_stack_drift.return_value = {"StackDriftDetectionId": "det-123"}
        fake_cfn.describe_stack_drift_detection_status.return_value = {
            "DetectionStatus": "DETECTION_COMPLETE",
            "StackDriftStatus": "IN_SYNC",
            "DriftedStackResourceCount": 0,
        }
        status, count, drifted = detect_stack_drift(fake_cfn, "MultiTenantSaaS-CFN", timeout_seconds=5)
        self.assertEqual((status, count, drifted), ("IN_SYNC", 0, []))
        fake_cfn.describe_stack_resource_drifts.assert_not_called()

    def test_detect_stack_drift_reports_drifted_logical_ids(self) -> None:
        fake_cfn = MagicMock()
        fake_cfn.detect_stack_drift.return_value = {"StackDriftDetectionId": "det-456"}
        fake_cfn.describe_stack_drift_detection_status.return_value = {
            "DetectionStatus": "DETECTION_COMPLETE",
            "StackDriftStatus": "DRIFTED",
            "DriftedStackResourceCount": 1,
        }
        fake_cfn.describe_stack_resource_drifts.return_value = {
            "StackResourceDrifts": [
                {"LogicalResourceId": "ItemsFunction", "StackResourceDriftStatus": "MODIFIED"}
            ]
        }
        status, count, drifted = detect_stack_drift(fake_cfn, "MultiTenantSaaS-CFN", timeout_seconds=5)
        self.assertEqual(status, "DRIFTED")
        self.assertEqual(count, 1)
        self.assertEqual(drifted, ["ItemsFunction(MODIFIED)"])

    def test_demo_script_contains_no_hardcoded_secrets(self) -> None:
        text = (SCRIPTS_DIR / "demo_e2e.py").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"AKIA[0-9A-Z]{16}")
        self.assertNotIn("TenantDemo#2026", text)

    def test_web_demo_ui_is_safe_and_respects_concurrency_limit(self) -> None:
        web_html = (SCRIPTS_DIR.parent / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", web_html, "Use textContent/DOM nodes to prevent XSS")
        self.assertNotIn("localStorage", web_html, "Do not persist secrets/tokens in localStorage")
        self.assertNotIn("TenantDemo#2026", web_html)
        self.assertIn("MAX_BURST_CONCURRENCY = 5", web_html)


if __name__ == "__main__":
    unittest.main()
