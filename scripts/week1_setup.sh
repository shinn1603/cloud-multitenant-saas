#!/bin/bash
# Week 1 Foundation Setup Script (Reviewed & Improved by Nguyen Phuoc Tho - 24110343)
# - Enforces AWS Academy Learner Lab constraints (us-east-1/us-west-2, LabRole)
# - Idempotent (prevents duplicate resource creation errors)
# - Configures S3 Block Public Access, SSE-S3 (AES256), Versioning, and standard Tags

set -Eeuo pipefail
export AWS_PAGER=""
trap 'echo "[ERROR] Script failed at line $LINENO" >&2' ERR

REGION="${1:-${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}}"
PROJECT_TAG="MultiTenantSaaS"
OWNER_TAG="24110343"
ENV_TAG="Development"
TABLE_NAME="MultiTenantSaaSData"

echo "================================================================="
echo " Week 1 Foundation Setup — Serverless Multi-Tenant SaaS"
echo " Timestamp (UTC+7): $(TZ='Asia/Ho_Chi_Minh' date '+%Y-%m-%d %H:%M:%S %z')"
echo "================================================================="

# 1. Validate allowed Learner Lab regions
if [[ "$REGION" != "us-east-1" && "$REGION" != "us-west-2" ]]; then
  echo "[ERROR] Region '$REGION' is not allowed. Learner Lab permits only us-east-1 or us-west-2." >&2
  exit 1
fi
echo "[OK] Region validated: $REGION"

# 2. Verify AWS caller identity
CALLER_JSON=$(aws sts get-caller-identity --region "$REGION" --output json)
ACCOUNT_ID=$(echo "$CALLER_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin)['Account'])")
CALLER_ARN=$(echo "$CALLER_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin)['Arn'])")
echo "[OK] AWS Account ID: $ACCOUNT_ID"
echo "[OK] Caller ARN    : $CALLER_ARN"

# 3. Verify pre-existing LabRole (do NOT create new IAM roles/users)
EXPECTED_ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/LabRole"
if LAB_ROLE_ARN=$(aws iam get-role --role-name LabRole --query 'Role.Arn' --output text 2>/dev/null); then
  echo "[OK] Verified LabRole: $LAB_ROLE_ARN"
else
  echo "[WARN] iam:GetRole not permitted; proceeding with standard role ARN: $EXPECTED_ROLE_ARN"
  LAB_ROLE_ARN="$EXPECTED_ROLE_ARN"
fi

# 4. Create or reuse S3 Artifact Bucket (idempotent) + security hardening + tags
BUCKET_NAME="saas-artifacts-${ACCOUNT_ID}-${REGION}"
if aws s3api head-bucket --bucket "$BUCKET_NAME" 2>/dev/null; then
  echo "[SKIP] S3 bucket already exists: s3://${BUCKET_NAME}"
else
  echo "[CREATE] Creating S3 bucket: s3://${BUCKET_NAME} in ${REGION}"
  if [[ "$REGION" == "us-east-1" ]]; then
    aws s3api create-bucket --bucket "$BUCKET_NAME" --region "$REGION" >/dev/null
  else
    aws s3api create-bucket \
      --bucket "$BUCKET_NAME" \
      --region "$REGION" \
      --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
  fi
fi

aws s3api put-public-access-block \
  --bucket "$BUCKET_NAME" \
  --region "$REGION" \
  --expected-bucket-owner "$ACCOUNT_ID" \
  --public-access-block-configuration \
  "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"

aws s3api put-bucket-encryption \
  --bucket "$BUCKET_NAME" \
  --region "$REGION" \
  --expected-bucket-owner "$ACCOUNT_ID" \
  --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'

aws s3api put-bucket-versioning \
  --bucket "$BUCKET_NAME" \
  --region "$REGION" \
  --expected-bucket-owner "$ACCOUNT_ID" \
  --versioning-configuration Status=Enabled

aws s3api put-bucket-tagging \
  --bucket "$BUCKET_NAME" \
  --region "$REGION" \
  --expected-bucket-owner "$ACCOUNT_ID" \
  --tagging "TagSet=[{Key=Project,Value=${PROJECT_TAG}},{Key=Owner,Value=${OWNER_TAG}},{Key=Environment,Value=${ENV_TAG}}]"
echo "[OK] S3 Block Public Access, AES256, Versioning, and 3 Tags applied on s3://${BUCKET_NAME}"

# 5. Create or reuse DynamoDB Single-Table Pool (idempotent) + tags
if aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$REGION" >/dev/null 2>&1; then
  echo "[SKIP] DynamoDB table already exists: $TABLE_NAME"
else
  echo "[CREATE] Creating DynamoDB table: $TABLE_NAME (PAY_PER_REQUEST)"
  aws dynamodb create-table \
    --table-name "$TABLE_NAME" \
    --attribute-definitions AttributeName=PK,AttributeType=S AttributeName=SK,AttributeType=S \
    --key-schema AttributeName=PK,KeyType=HASH AttributeName=SK,KeyType=RANGE \
    --billing-mode PAY_PER_REQUEST \
    --tags Key=Project,Value="$PROJECT_TAG" Key=Owner,Value="$OWNER_TAG" Key=Environment,Value="$ENV_TAG" \
    --region "$REGION" >/dev/null
  echo "[WAIT] Waiting for DynamoDB table '$TABLE_NAME' to become ACTIVE..."
  aws dynamodb wait table-exists --table-name "$TABLE_NAME" --region "$REGION"
fi

TABLE_ARN=$(aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$REGION" --query 'Table.TableArn' --output text)
aws dynamodb tag-resource \
  --resource-arn "$TABLE_ARN" \
  --tags Key=Project,Value="$PROJECT_TAG" Key=Owner,Value="$OWNER_TAG" Key=Environment,Value="$ENV_TAG" \
  --region "$REGION"
echo "[OK] DynamoDB table ACTIVE & tagged: $TABLE_ARN"

echo "================================================================="
echo " Foundation Setup Completed Successfully"
echo " Account ID : $ACCOUNT_ID | Region : $REGION"
echo " S3 Bucket  : s3://${BUCKET_NAME}"
echo " DynamoDB   : $TABLE_NAME"
echo " IAM Role   : $LAB_ROLE_ARN"
echo " Tags       : Project=${PROJECT_TAG}, Owner=${OWNER_TAG}, Environment=${ENV_TAG}"
echo "================================================================="
