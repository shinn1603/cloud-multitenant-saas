#!/bin/bash
# Week 3 CloudFormation Deployment Script — Serverless Multi-Tenant SaaS (24110343)
# Packages the 3 Lambda services, uploads to S3 artifact bucket, validates and deploys infra/template.yaml.

set -Eeuo pipefail
export AWS_PAGER=""
trap 'echo "[ERROR] Script failed at line $LINENO" >&2' ERR

REGION="${1:-${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}}"
STACK_NAME="${STACK_NAME:-MultiTenantSaaS-CFN}"
STAGE_NAME="${STAGE_NAME:-prod}"
EXISTING_TABLE_NAME="${TABLE_NAME:-MultiTenantSaaSData}"
CREATE_TABLE="${CREATE_DYNAMODB_TABLE:-false}"
SSM_PARAM_NAME="${JWT_SECRET_PARAM:-/multitenant-saas/jwt-secret}"
PROJECT_TAG="MultiTenantSaaS"
OWNER_TAG="24110343"
ENV_TAG="Development"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SRC_DIR="${REPO_ROOT}/src"
TEMPLATE_FILE="${REPO_ROOT}/infra/template.yaml"
BUILD_DIR="/tmp/multitenant-saas-cfn-build"
OUTPUT_FILE="/tmp/week3_cfn_outputs.json"

echo "================================================================="
echo " Week 3 CloudFormation Deployment — Serverless Multi-Tenant SaaS"
echo " Timestamp (UTC+7): $(TZ='Asia/Ho_Chi_Minh' date '+%Y-%m-%d %H:%M:%S %z')"
echo "================================================================="

if [[ "$REGION" != "us-east-1" && "$REGION" != "us-west-2" ]]; then
  echo "[ERROR] Region '$REGION' is not allowed. Learner Lab permits only us-east-1 or us-west-2." >&2
  exit 1
fi

ACCOUNT_ID=$(aws sts get-caller-identity --region "$REGION" --query 'Account' --output text)
LAB_ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/LabRole"
BUCKET_NAME="${ARTIFACT_BUCKET:-saas-artifacts-${ACCOUNT_ID}-${REGION}}"
echo "[OK] Account ID: $ACCOUNT_ID | Region: $REGION | Stack: $STACK_NAME"

# Ensure S3 artifact bucket exists
if ! aws s3api head-bucket --bucket "$BUCKET_NAME" 2>/dev/null; then
  echo "[ERROR] Artifact bucket '$BUCKET_NAME' not found. Run ./scripts/week1_setup.sh $REGION first." >&2
  exit 1
fi

# Verify LabRole exists (never create IAM roles/users in Learner Lab)
if aws iam get-role --role-name LabRole --query 'Role.Arn' --output text >/dev/null 2>&1; then
  echo "[OK] Verified LabRole: $LAB_ROLE_ARN"
else
  echo "[WARN] iam:GetRole not permitted; proceeding with standard role ARN: $LAB_ROLE_ARN"
fi

# When reusing Week 1 DynamoDB table, verify it exists before deploying stack
if [[ "$CREATE_TABLE" == "false" ]]; then
  if ! aws dynamodb describe-table --table-name "$EXISTING_TABLE_NAME" --region "$REGION" >/dev/null 2>&1; then
    echo "[ERROR] DynamoDB table '$EXISTING_TABLE_NAME' not found. Run ./scripts/week1_setup.sh $REGION or set CREATE_DYNAMODB_TABLE=true." >&2
    exit 1
  fi
  echo "[OK] Reusing existing DynamoDB table: $EXISTING_TABLE_NAME"
fi

# Ensure JWT secret exists as SSM SecureString (CloudFormation does not create SecureString natively)
if aws ssm get-parameter --name "$SSM_PARAM_NAME" --region "$REGION" >/dev/null 2>&1; then
  echo "[SKIP] SSM SecureString already exists: $SSM_PARAM_NAME"
else
  GENERATED_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
  aws ssm put-parameter \
    --name "$SSM_PARAM_NAME" \
    --type SecureString \
    --value "$GENERATED_SECRET" \
    --tags Key=Project,Value="$PROJECT_TAG" Key=Owner,Value="$OWNER_TAG" Key=Environment,Value="$ENV_TAG" \
    --region "$REGION" >/dev/null
  unset GENERATED_SECRET
  echo "[CREATE] SSM SecureString created: $SSM_PARAM_NAME"
fi

# Package and upload Lambda zip artifacts to S3
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

package_and_upload() {
  local service_dir="$1"
  local zip_path="${BUILD_DIR}/${service_dir}.zip"

  python3 - "$SRC_DIR" "$service_dir" "$zip_path" <<'PYEOF'
import os
import sys
import zipfile

src_root, service_name, out_zip = sys.argv[1], sys.argv[2], sys.argv[3]
with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
    for pkg in ("shared", service_name):
        pkg_dir = os.path.join(src_root, pkg)
        for root, dirs, files in os.walk(pkg_dir):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for fname in sorted(files):
                if fname.endswith(".pyc"):
                    continue
                full = os.path.join(root, fname)
                rel = os.path.relpath(full, src_root)
                zf.write(full, rel)
PYEOF

  local sha_short
  sha_short=$(python3 -c "import hashlib, sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()[:12])" "$zip_path")
  local s3_key="cfn-artifacts/${service_dir}-${sha_short}.zip"
  aws s3 cp "$zip_path" "s3://${BUCKET_NAME}/${s3_key}" --region "$REGION" >/dev/null
  echo "[UPLOAD] s3://${BUCKET_NAME}/${s3_key}" >&2
  echo "$s3_key"
}

AUTH_KEY=$(package_and_upload "auth_service")
AUTHZ_KEY=$(package_and_upload "authorizer")
ITEMS_KEY=$(package_and_upload "items_service")

# Validate template before deployment
aws cloudformation validate-template \
  --template-body "file://${TEMPLATE_FILE}" \
  --region "$REGION" >/dev/null
echo "[OK] CloudFormation template validated: $TEMPLATE_FILE"

# Deploy CloudFormation stack
aws cloudformation deploy \
  --stack-name "$STACK_NAME" \
  --template-file "$TEMPLATE_FILE" \
  --region "$REGION" \
  --no-fail-on-empty-changeset \
  --tags "Project=${PROJECT_TAG}" "Owner=${OWNER_TAG}" "Environment=${ENV_TAG}" \
  --parameter-overrides \
    ProjectTag="$PROJECT_TAG" \
    OwnerTag="$OWNER_TAG" \
    EnvironmentTag="$ENV_TAG" \
    StageName="$STAGE_NAME" \
    LabRoleArn="$LAB_ROLE_ARN" \
    ArtifactBucketName="$BUCKET_NAME" \
    AuthCodeKey="$AUTH_KEY" \
    AuthorizerCodeKey="$AUTHZ_KEY" \
    ItemsCodeKey="$ITEMS_KEY" \
    JwtSecretParamName="$SSM_PARAM_NAME" \
    CreateDynamoDBTable="$CREATE_TABLE" \
    ExistingTableName="$EXISTING_TABLE_NAME"

# Export non-secret stack outputs for Week 3 tests
python3 - "$STACK_NAME" "$REGION" "$ACCOUNT_ID" "$STAGE_NAME" "$OUTPUT_FILE" <<'PYEOF'
import json
import sys
import boto3

stack_name, region, account_id, stage, out_file = sys.argv[1:6]
cfn = boto3.client("cloudformation", region_name=region)
resp = cfn.describe_stacks(StackName=stack_name)
outputs = {o["OutputKey"]: o["OutputValue"] for o in resp["Stacks"][0].get("Outputs", [])}

payload = {
    "stack_name": stack_name,
    "account_id": account_id,
    "region": region,
    "stage": stage,
    "api_id": outputs.get("ApiId", ""),
    "api_url": outputs.get("ApiUrl", ""),
    "table_name": outputs.get("TableName", ""),
    "free_plan_id": outputs.get("FreePlanId", ""),
    "pro_plan_id": outputs.get("ProPlanId", ""),
    "auth_function_name": outputs.get("AuthFunctionName", ""),
    "authorizer_function_name": outputs.get("AuthorizerFunctionName", ""),
    "items_function_name": outputs.get("ItemsFunctionName", ""),
    "auth_log_group": outputs.get("AuthLogGroupName", ""),
    "items_log_group": outputs.get("ItemsLogGroupName", ""),
    "dashboard_name": outputs.get("DashboardName", ""),
    "api_key_ids": {
        "acme": outputs.get("AcmeApiKeyId", ""),
        "beta": outputs.get("BetaApiKeyId", ""),
        "globex": outputs.get("GlobexApiKeyId", ""),
    },
}
with open(out_file, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2)
print(f"API URL       : {payload['api_url']}")
print(f"DynamoDB Table: {payload['table_name']}")
print(f"Outputs saved : {out_file}")
PYEOF
