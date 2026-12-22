"""Local structural and Learner Lab compliance checks for infra/template.yaml."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = REPO_ROOT / "infra" / "template.yaml"
DEPLOY_SCRIPT_PATH = REPO_ROOT / "scripts" / "deploy_stack.sh"


def _parse_resources(text: str) -> dict[str, tuple[str, str]]:
    """Extract logical resource IDs mapped to (resource_type, block_text)."""
    match = re.search(r"^Resources:\s*$", text, re.MULTILINE)
    if not match:
        raise AssertionError("Missing Resources section")
    after_resources = text[match.end() :]
    end_match = re.search(r"^[A-Za-z]+:\s*$", after_resources, re.MULTILINE)
    resources_body = after_resources[: end_match.start()] if end_match else after_resources

    entries: list[tuple[str, int]] = [
        (m.group(1), m.start())
        for m in re.finditer(r"^  ([A-Za-z0-9]+):\s*$", resources_body, re.MULTILINE)
    ]
    parsed: dict[str, tuple[str, str]] = {}
    for idx, (logical_id, start_pos) in enumerate(entries):
        if logical_id in parsed:
            raise AssertionError(f"Duplicate logical resource ID: {logical_id}")
        end_pos = entries[idx + 1][1] if idx + 1 < len(entries) else len(resources_body)
        block = resources_body[start_pos:end_pos]
        type_match = re.search(r"^\s{4}Type:\s*([A-Za-z0-9:]+)\s*$", block, re.MULTILINE)
        if not type_match:
            raise AssertionError(f"Resource {logical_id} missing Type")
        parsed[logical_id] = (type_match.group(1), block)
    return parsed


class CloudFormationTemplateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = TEMPLATE_PATH.read_text(encoding="utf-8")
        self.resources = _parse_resources(self.text)

    def test_valid_indentation_and_no_learner_lab_traps(self) -> None:
        self.assertNotIn("\t", self.text, "YAML template must not contain tab characters")
        self.assertIn("AWSTemplateFormatVersion: '2010-09-09'", self.text)
        active_resources = "\n".join(
            line for line in self.text.split("Resources:", 1)[1].splitlines()
            if not line.lstrip().startswith("#")
        )
        self.assertNotIn("SecureString", active_resources,
                         "CloudFormation cannot create SSM SecureString natively")
        self.assertNotIn("ReservedConcurrentExecutions", active_resources,
                         "Avoid ReservedConcurrentExecutions in 10-concurrency Learner Lab")
        self.assertNotIn("AWS::IAM::Role", active_resources, "Must reuse LabRole, never create IAM roles")
        self.assertNotIn("AWS::IAM::User", active_resources, "Must not create IAM users")
        self.assertNotIn("Cognito", active_resources, "Cognito is forbidden")

    def test_lambdas_use_labrole_ssm_and_standard_tags(self) -> None:
        lambdas = {k: v[1] for k, v in self.resources.items() if v[0] == "AWS::Lambda::Function"}
        self.assertEqual(set(lambdas.keys()), {"AuthFunction", "AuthorizerFunction", "ItemsFunction"})
        for name, block in lambdas.items():
            with self.subTest(lambda_fn=name):
                self.assertIn("Runtime: python3.12", block)
                self.assertIn("Role: !Ref LabRoleArn", block)
                self.assertIn("JWT_SECRET_PARAM: !Ref JwtSecretParamName", block)
                for tag_key in ("Key: Project", "Key: Owner", "Key: Environment"):
                    self.assertIn(tag_key, block)

    def test_dynamodb_encryption_and_log_retention(self) -> None:
        _, ddb_block = self.resources["SaasDataTable"]
        self.assertIn("BillingMode: PAY_PER_REQUEST", ddb_block)
        self.assertIn("SSEEnabled: true", ddb_block)

        log_groups = {k: v[1] for k, v in self.resources.items() if v[0] == "AWS::Logs::LogGroup"}
        self.assertEqual(len(log_groups), 3)
        for name, block in log_groups.items():
            with self.subTest(log_group=name):
                self.assertIn("RetentionInDays: !Ref LogRetentionDays", block)

    def test_deployment_depends_on_all_methods_and_cors_responses(self) -> None:
        method_ids = {k for k, (rtype, _) in self.resources.items() if rtype == "AWS::ApiGateway::Method"}
        gw_resp_ids = {k for k, (rtype, _) in self.resources.items() if rtype == "AWS::ApiGateway::GatewayResponse"}
        self.assertEqual(len(method_ids), 13)  # 8 business + 5 OPTIONS CORS methods
        self.assertEqual(gw_resp_ids, {"Default4xxGatewayResponse", "Default5xxGatewayResponse"})

        _, dep_block = self.resources["ApiDeployment"]
        depends = set(re.findall(r"^\s{6}-\s+([A-Za-z0-9]+)\s*$", dep_block, re.MULTILINE))
        self.assertEqual(depends, method_ids | gw_resp_ids)

        for gid in gw_resp_ids:
            _, block = self.resources[gid]
            self.assertIn("\"'*'\"", block)
            self.assertIn("Content-Type,Authorization,x-api-key", block)

    def test_cloudwatch_dashboard_json_and_alarms(self) -> None:
        _, dash_block = self.resources["ObservabilityDashboard"]
        self.assertNotIn("Tags:", dash_block, "AWS::CloudWatch::Dashboard does not support Tags in CFN")
        match = re.search(r"DashboardBody:\s*!Sub\s*\n\s*-\s*\|-\n(.*?)\n\s*-\s*ResolvedTableName:", dash_block, re.DOTALL)
        self.assertIsNotNone(match, "Could not locate DashboardBody JSON block")
        raw_json_lines = [line[10:] for line in match.group(1).splitlines()]
        parsed = json.loads("\n".join(raw_json_lines))
        self.assertEqual(len(parsed["widgets"]), 6)

        alarms = {k: v[1] for k, v in self.resources.items() if v[0] == "AWS::CloudWatch::Alarm"}
        self.assertEqual(alarms.keys(), {"Api5xxAlarm", "ItemsLambdaErrorsAlarm", "LambdaConcurrencyAlarm"})
        for name, block in alarms.items():
            with self.subTest(alarm=name):
                self.assertIn("TreatMissingData: notBreaching", block)
                self.assertIn("Key: Project", block)

    def test_no_hardcoded_secrets_in_template_or_deploy_script(self) -> None:
        deploy_text = DEPLOY_SCRIPT_PATH.read_text(encoding="utf-8")
        for label, content in (("template.yaml", self.text), ("deploy_stack.sh", deploy_text)):
            with self.subTest(file=label):
                self.assertNotRegex(content, r"AKIA[0-9A-Z]{16}")
                self.assertNotIn("TenantDemo#2026", content)


if __name__ == "__main__":
    unittest.main()
