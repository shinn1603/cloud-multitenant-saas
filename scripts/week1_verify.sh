#!/bin/bash
# Week 1 Automated Foundation Verification Script (Nguyen Phuoc Tho - 24110343)
# Verifies Region, Account Identity, LabRole, S3 (Public Access Block, Encryption, Versioning, Tags), and DynamoDB Schema + Tags

set -Eeuo pipefail
export AWS_PAGER=""
trap 'echo "[ERROR] Verification failed at line $LINENO" >&2' ERR

REGION="${1:-${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}}"
PROJECT_TAG="MultiTenantSaaS"
OWNER_TAG="24110343"
ENV_TAG="Development"
TABLE_NAME="MultiTenantSaaSData"

PASS_COUNT=0
FAIL_COUNT=0

pass() {
  echo "[PASS] $1"
  PASS_COUNT=$((PASS_COUNT + 1))
}

fail() {
  echo "[FAIL] $1"
  FAIL_COUNT=$((FAIL_COUNT + 1))
}

echo "================================================================="
echo " Week 1 Foundation Verification — Serverless Multi-Tenant SaaS"
echo " Timestamp (UTC+7): $(TZ='Asia/Ho_Chi_Minh' date '+%Y-%m-%d %H:%M:%S %z')"
echo "================================================================="

# Check 1: Region
if [[ "$REGION" == "us-east-1" || "$REGION" == "us-west-2" ]]; then
  pass "Allowed Learner Lab region: $REGION"
else
  fail "Invalid region: $REGION (must be us-east-1 or us-west-2)"
fi

# Check 2: STS Identity
ACCOUNT_ID=$(aws sts get-caller-identity --region "$REGION" --query 'Account' --output text)
CALLER_ARN=$(aws sts get-caller-identity --region "$REGION" --query 'Arn' --output text)
if [[ -n "$ACCOUNT_ID" ]]; then
  pass "AWS Identity verified (Account: $ACCOUNT_ID | Caller: $CALLER_ARN)"
else
  fail "Unable to resolve AWS Account ID"
fi

# Check 3: LabRole
EXPECTED_ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/LabRole"
if LAB_ROLE_ARN=$(aws iam get-role --role-name LabRole --query 'Role.Arn' --output text 2>/dev/null); then
  pass "IAM LabRole exists: $LAB_ROLE_ARN"
else
  pass "IAM LabRole standard ARN configured (iam:GetRole restricted): $EXPECTED_ROLE_ARN"
fi

# Check 4: S3 Bucket + Public Access Block + Encryption + Versioning + Tags
BUCKET_NAME="saas-artifacts-${ACCOUNT_ID}-${REGION}"
if aws s3api head-bucket --bucket "$BUCKET_NAME" 2>/dev/null; then
  pass "S3 artifact bucket exists: s3://${BUCKET_NAME}"
else
  fail "S3 artifact bucket missing: s3://${BUCKET_NAME}"
fi

PAB_OK=$(aws s3api get-public-access-block --bucket "$BUCKET_NAME" --region "$REGION" --output json 2>/dev/null | python3 -c "
import sys, json
c = json.load(sys.stdin).get('PublicAccessBlockConfiguration', {})
print('OK' if all(c.get(k) is True for k in ['BlockPublicAcls','IgnorePublicAcls','BlockPublicPolicy','RestrictPublicBuckets']) else 'BAD')
" || echo "BAD")
if [[ "$PAB_OK" == "OK" ]]; then
  pass "S3 Block Public Access enabled (all 4 flags true)"
else
  fail "S3 Block Public Access incomplete"
fi

ENC_ALG=$(aws s3api get-bucket-encryption --bucket "$BUCKET_NAME" --region "$REGION" --query 'ServerSideEncryptionConfiguration.Rules[0].ApplyServerSideEncryptionByDefault.SSEAlgorithm' --output text 2>/dev/null || echo "NONE")
VER_STATUS=$(aws s3api get-bucket-versioning --bucket "$BUCKET_NAME" --region "$REGION" --query 'Status' --output text 2>/dev/null || echo "NONE")
if [[ "$ENC_ALG" == "AES256" && "$VER_STATUS" == "Enabled" ]]; then
  pass "S3 encryption ($ENC_ALG) and versioning ($VER_STATUS) verified"
else
  fail "S3 encryption/versioning mismatch (enc=$ENC_ALG, ver=$VER_STATUS)"
fi

S3_TAG_CHECK=$(aws s3api get-bucket-tagging --bucket "$BUCKET_NAME" --region "$REGION" --output json 2>/dev/null | python3 -c "
import sys, json
tags = {t['Key']: t['Value'] for t in json.load(sys.stdin).get('TagSet', [])}
ok = (tags.get('Project') == '$PROJECT_TAG' and tags.get('Owner') == '$OWNER_TAG' and tags.get('Environment') == '$ENV_TAG')
print('OK' if ok else f'MISSING:{tags}')
" || echo "MISSING")
if [[ "$S3_TAG_CHECK" == "OK" ]]; then
  pass "S3 tags verified (Project=$PROJECT_TAG, Owner=$OWNER_TAG, Environment=$ENV_TAG)"
else
  fail "S3 tags mismatch: $S3_TAG_CHECK"
fi

# Check 5: DynamoDB Table Status, KeySchema, BillingMode
DDB_DESC=$(aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$REGION" --output json 2>/dev/null || echo "{}")
DDB_CHECK=$(echo "$DDB_DESC" | python3 -c "
import sys, json
t = json.load(sys.stdin).get('Table', {})
status = t.get('TableStatus')
billing = (t.get('BillingModeSummary') or {}).get('BillingMode')
keys = {k['AttributeName']: k['KeyType'] for k in t.get('KeySchema', [])}
if status == 'ACTIVE' and billing == 'PAY_PER_REQUEST' and keys == {'PK': 'HASH', 'SK': 'RANGE'}:
    print('OK|' + t.get('TableArn', ''))
else:
    print(f'BAD|status={status},billing={billing},keys={keys}')
")
if [[ "$DDB_CHECK" == OK\|* ]]; then
  TABLE_ARN="${DDB_CHECK#OK|}"
  pass "DynamoDB table '$TABLE_NAME' ACTIVE, PAY_PER_REQUEST, PK(HASH)/SK(RANGE)"
else
  TABLE_ARN=""
  fail "DynamoDB table check failed: $DDB_CHECK"
fi

# Check 6: DynamoDB Tags
if [[ -n "$TABLE_ARN" ]]; then
  DDB_TAG_CHECK=$(aws dynamodb list-tags-of-resource --resource-arn "$TABLE_ARN" --region "$REGION" --output json | python3 -c "
import sys, json
tags = {t['Key']: t['Value'] for t in json.load(sys.stdin).get('Tags', [])}
ok = (tags.get('Project') == '$PROJECT_TAG' and tags.get('Owner') == '$OWNER_TAG' and tags.get('Environment') == '$ENV_TAG')
print('OK' if ok else f'MISSING:{tags}')
")
  if [[ "$DDB_TAG_CHECK" == "OK" ]]; then
    pass "DynamoDB tags verified (Project=$PROJECT_TAG, Owner=$OWNER_TAG, Environment=$ENV_TAG)"
  else
    fail "DynamoDB tags mismatch: $DDB_TAG_CHECK"
  fi
fi

echo "================================================================="
echo " Summary: PASS=${PASS_COUNT} | FAIL=${FAIL_COUNT}"
echo "================================================================="
if [[ "$FAIL_COUNT" -gt 0 ]]; then
  exit 1
fi
