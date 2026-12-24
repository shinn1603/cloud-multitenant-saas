# Serverless Multi-Tenant SaaS Backend with Per-Tenant Data Isolation

- **Học phần:** Điện toán đám mây (Cloud Computing) — Đợt 2, HK1 2026–2027 (HCMUTE)
- **Giảng viên hướng dẫn (GVHD):** TS. Huỳnh Xuân Phụng
- **Thực hiện:** Nguyễn Phước Thọ — MSSV: `24110343` (Nhóm 1 thành viên)
- **GitHub Repository:** `https://github.com/shinn1603/cloud-multitenant-saas`
- **Môi trường triển khai:** AWS Academy Learner Lab (`us-east-1`, IAM `LabRole`)

---

## 1. Mục tiêu đề tài
Thiết kế và triển khai một backend SaaS đa khách hàng (**Multi-Tenant Pool Model**) trên nền tảng AWS Serverless, đảm bảo:
1. **Không sử dụng Amazon Cognito:** Tự phát hành và xác thực JWT (`HS256`) thông qua Lambda Authorizer; khóa ký JWT lưu an toàn trong **SSM Parameter Store (`SecureString`)**, tuyệt đối không đặt cố định trong mã nguồn.
2. **Cô lập dữ liệu logic theo Tenant (Per-Tenant Data Isolation):** Cách ly dữ liệu ở tầng ứng dụng (mô hình Pool dùng chung bảng DynamoDB) bằng Partition Key bắt buộc `PK = TENANT#<tenant_id>` lấy từ Authorizer Context, kết hợp kiểm tra khớp `apiKeyId` để chặn truy cập chéo và giả mạo `tenant_id`.
3. **Giới hạn theo gói dịch vụ (Plan-Based Usage Limits):** Cấu hình **API Gateway REST API v1 Usage Plans & API Keys** để kiểm tra `x-api-key` và giới hạn tốc độ (`FREE` vs `PRO`), kết hợp kiểm soát số bản ghi tối đa trong Lambda.
4. **Đo lường & Báo cáo chi phí theo Tenant (Per-Tenant Cost Report):** Ghi Structured JSON Logs (`tenant_id`, `plan`, `duration_ms`, `dynamodb_rcu`, `dynamodb_wcu`) vào CloudWatch Logs và truy vấn qua CloudWatch Logs Insights.

---

## 2. Tuân thủ ràng buộc AWS Academy Learner Lab
- **Region:** Chỉ sử dụng `us-east-1` hoặc `us-west-2`.
- **IAM Role:** Không tạo IAM User/Role mới; sử dụng sẵn `arn:aws:iam::<ACCOUNT_ID>:role/LabRole` (vì vậy không dùng cách ly IAM theo từng tenant mà áp dụng cách ly logic ở tầng ứng dụng).
- **Giới hạn Compute:** Tối đa `10` Lambda concurrent executions.
- **Dịch vụ cốt lõi:** `Amazon API Gateway (REST API v1)`, `AWS Lambda (Python 3.12)`, `Amazon DynamoDB`, `Amazon CloudWatch` *(và `Amazon S3` phục vụ lưu trữ gói triển khai/static demo)*.
- **Gắn thẻ tài nguyên (Tagging):** Mọi tài nguyên đều gắn đủ 3 thẻ chuẩn:
  - `Project = MultiTenantSaaS`
  - `Owner = 24110343`
  - `Environment = Development`

---

## 3. Lộ trình thực hiện 4 tuần
- **Tuần 1:** Nghiên cứu dịch vụ, thiết kế kiến trúc & sơ đồ hệ thống, khởi tạo hạ tầng nền tảng (`S3`, `DynamoDB`, kiểm tra `LabRole`, gắn Tags) và công cụ kiểm tra tự động.
- **Tuần 2:** Triển khai Auth Lambda (tự cấp HS256 JWT), Lambda Authorizer, Items CRUD Lambda cô lập theo tenant, cấu hình API Gateway REST API + Usage Plans & API Keys.
- **Tuần 3:** Chuyển toàn bộ hạ tầng sang **AWS CloudFormation IaC** (lưu `JWT_SECRET` trong SSM Parameter Store/Secrets Manager), kiểm thử bảo mật cross-tenant & throttling `429`, thiết lập CloudWatch Dashboard/Alarms và Per-Tenant Cost Report.
- **Tuần 4:** Kiểm thử tổng thể, đối soát chi phí Cost Explorer, dọn dẹp tài nguyên, hoàn thiện báo cáo tổng kết và video demo.

---

## 4. Hướng dẫn triển khai, kiểm thử & dọn dẹp tài nguyên

### Triển khai Tuần 1–2 trên AWS CloudShell (`us-east-1`)
```bash
git clone https://github.com/shinn1603/cloud-multitenant-saas.git
cd cloud-multitenant-saas
chmod +x scripts/week1_setup.sh scripts/week1_verify.sh scripts/week2_deploy.sh

# 1. Hạ tầng nền tảng Tuần 1 (S3 Bucket & bảng DynamoDB MultiTenantSaaSData)
./scripts/week1_setup.sh us-east-1
./scripts/week1_verify.sh us-east-1

# 2. Triển khai lõi Tuần 2 (SSM SecureString, 3 Lambda, REST API v1, Usage Plans & API Keys)
./scripts/week2_deploy.sh us-east-1

# 3. Nạp dữ liệu 3 tenant mẫu (acme FREE, beta PRO, globex SUSPENDED)
export DEMO_TENANT_PASSWORD="<your-demo-password-min-8-chars>"
python3 scripts/week2_seed.py --region us-east-1
```

### Triển khai Tuần 3 bằng AWS CloudFormation IaC (`us-east-1`)
```bash
# 1. Đóng gói Lambda lên S3, validate và deploy toàn bộ stack MultiTenantSaaS-CFN
CREATE_DYNAMODB_TABLE=true bash scripts/deploy_stack.sh us-east-1

# 2. Nạp 3 tenant mẫu vào bảng DynamoDB riêng của stack CloudFormation
read -s -p "Demo password: " DEMO_TENANT_PASSWORD && echo && export DEMO_TENANT_PASSWORD
python3 scripts/week2_seed.py --region us-east-1 --outputs-file /tmp/week3_cfn_outputs.json --table-name MultiTenantSaaS-CFN-Data

# 3. Kiểm thử bảo mật cross-tenant & throttling 429 (đạt PASS=20, FAIL=0; <= 6 luồng)
python3 scripts/week3_security_test.py --region us-east-1 | tee /tmp/week3_security_test.log

# 4. Xuất Per-Tenant Cost Report từ CloudWatch Logs Insights
python3 scripts/cost_report.py --region us-east-1 --hours 168 --out-md /tmp/cost-report.md --out-json /tmp/cost-report.json
```

### Kiểm thử cục bộ & Smoke test Tuần 2
```bash
# Kiểm thử đơn vị cục bộ (JWT, Authorizer, mô phỏng cách ly, CloudFormation JSON, Cost Report)
python3 -m unittest discover -s tests -v

# Kiểm thử smoke test cho stack Tuần 2 (đạt PASS=17, FAIL=0)
export DEMO_TENANT_PASSWORD="<your-demo-password-min-8-chars>"
python3 scripts/week2_smoke_test.py --region us-east-1
```

### Dọn dẹp tài nguyên sau buổi thực hành (Cleanup)
*(Xóa stack CloudFormation Tuần 3 và/hoặc dọn sạch S3 bucket + bảng DynamoDB Tuần 1 để tránh phát sinh chi phí)*:
```bash
# Xóa toàn bộ tài nguyên do CloudFormation quản lý (API GW, Lambdas, Dashboard, Alarms, CFN DynamoDB table)
aws cloudformation delete-stack --stack-name MultiTenantSaaS-CFN --region us-east-1
aws cloudformation wait stack-delete-complete --stack-name MultiTenantSaaS-CFN --region us-east-1

# Xóa S3 (gồm Versions/DeleteMarkers) và bảng DynamoDB nền tảng Tuần 1 khi nghiệm thu cuối đợt
bash scripts/week1_cleanup.sh us-east-1
```

---

## 5. Cấu trúc thư mục (Cập nhật Tuần 3)
```text
cloud-multitenant-saas/
├── docs/
│   ├── architecture.md          # Nghiên cứu dịch vụ, thiết kế DynamoDB, JWT, bảo mật & Cost Model
│   ├── architecture-diagram.png # Sơ đồ kiến trúc thực tế (CloudFormation, SSM, CloudWatch)
│   ├── worklog-week1.md         # Nhật ký công việc & khai báo AI Tuần 1 (Markdown)
│   ├── worklog-week2.md         # Nhật ký công việc & khai báo AI Tuần 2 (Markdown)
│   └── worklog-week3.md         # Nhật ký công việc & khai báo AI Tuần 3 (Markdown)
├── evidence/
│   ├── week1/                   # Ảnh chụp minh chứng hạ tầng nền tảng Tuần 1
│   ├── week2/                   # 11 ảnh chụp triển khai & smoke test Tuần 2
│   └── week3/                   # 10 ảnh CloudFormation, security test, CloudWatch & file cost report
├── infra/
│   └── template.yaml            # CloudFormation IaC (API GW, Lambdas, DynamoDB, Dashboard, Alarms)
├── scripts/
│   ├── week1_setup.sh           # Khởi tạo S3, DynamoDB, Tags
│   ├── week1_verify.sh          # Kiểm tra tự động cấu hình Tuần 1 (PASS=9)
│   ├── week1_cleanup.sh         # Dọn dẹp sạch S3 (Versions/DeleteMarkers) và DynamoDB
│   ├── week2_deploy.sh          # Triển khai CLI Tuần 2 (SSM, 3 Lambda, REST API v1, Usage Plans)
│   ├── week2_seed.py            # Nạp 3 tenant mẫu và user PBKDF2-SHA256
│   ├── week2_smoke_test.py      # Kiểm thử live API Tuần 2 (PASS=17)
│   ├── deploy_stack.sh          # Đóng gói SHA256 lên S3, validate & deploy CloudFormation
│   ├── week3_security_test.py   # Test cross-tenant, spoof, mismatch, quota & 429 (PASS=20)
│   └── cost_report.py           # Truy vấn CloudWatch Logs Insights xuất Per-Tenant Cost Report
├── src/
│   ├── shared/                  # jwt_utils.py, http_utils.py, ssm_utils.py
│   ├── auth_service/            # Lambda cấp self-issued HS256 JWT (/health, /auth/login)
│   ├── authorizer/              # Lambda Authorizer TOKEN gắn tenant context
│   └── items_service/           # Lambda CRUD /items, /tenant/usage & cách ly PK
├── tests/
│   ├── test_unit_jwt.py         # Unit test JWT, PBKDF2, HTTP & SSM cache
│   ├── test_unit_isolation.py   # Unit test Authorizer & mô phỏng cách ly tenant
│   ├── test_cfn_template.py     # Kiểm tra cú pháp, Dashboard JSON & tuân thủ Lab cho CFN
│   ├── test_security_cross_tenant.py # Test tấn công chéo tenant & giả mạo token
│   └── test_cost_report.py      # Test công thức chi phí & bảng Markdown cost_report.py
├── .gitattributes
├── .gitignore
└── README.md
```
