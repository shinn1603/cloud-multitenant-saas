# Serverless Multi-Tenant SaaS Backend with Per-Tenant Data Isolation

- **Học phần:** Điện toán đám mây (Cloud Computing) — Đợt 2, HK1 2026–2027 (HCMUTE)
- **Giảng viên hướng dẫn (GVHD):** TS. Huỳnh Xuân Phụng
- **Thực hiện:** Nguyễn Phước Thọ — MSSV: `24110343` (Nhóm 1 thành viên)
- **GitHub Repository:** `https://github.com/shinn1603/cloud-multitenant-saas`
- **Môi trường triển khai:** AWS Academy Learner Lab (`us-east-1`, IAM `LabRole`)

---

## 1. Mục tiêu đề tài
Thiết kế và triển khai một backend SaaS đa khách hàng (**Multi-Tenant Pool Model**) trên nền tảng AWS Serverless, đảm bảo:
1. **Không sử dụng Amazon Cognito:** Tự phát hành và xác thực JWT (`HS256`) thông qua Lambda Authorizer; khóa ký JWT dự kiến lưu an toàn trong **SSM Parameter Store (`SecureString`) / Secrets Manager** khi triển khai đầy đủ.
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

## 4. Hướng dẫn triển khai & dọn dẹp tài nguyên (Tuần 1)

### Triển khai và kiểm tra trên AWS CloudShell (`us-east-1`)
```bash
git clone https://github.com/shinn1603/cloud-multitenant-saas.git
cd cloud-multitenant-saas
chmod +x scripts/week1_setup.sh scripts/week1_verify.sh

# 1. Tạo S3 Artifact Bucket (Block Public Access, AES256, Versioning) và bảng DynamoDB MultiTenantSaaSData
./scripts/week1_setup.sh us-east-1

# 2. Kiểm tra tự động 9 hạng mục cấu hình và Tags
./scripts/week1_verify.sh us-east-1
```

### Dọn dẹp tài nguyên sau buổi thực hành (Cleanup)
*(Trong giai đoạn thử nghiệm hoặc sau khi nghiệm thu, chạy các lệnh sau để xóa sạch tài nguyên tránh phát sinh chi phí)*:
```bash
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
BUCKET_NAME="saas-artifacts-${ACCOUNT_ID}-us-east-1"

# 1. Xóa toàn bộ phiên bản object (do bucket đã bật Versioning) và xóa S3 Bucket
aws s3api list-object-versions --bucket "$BUCKET_NAME" --output json \
  --query '{Objects: Versions[].{Key:Key,VersionId:VersionId}}' > /tmp/versions.json || true
aws s3 rm "s3://${BUCKET_NAME}" --recursive || true
aws s3api delete-bucket --bucket "$BUCKET_NAME" --region us-east-1

# 2. Xóa bảng DynamoDB MultiTenantSaaSData
aws dynamodb delete-table --table-name MultiTenantSaaSData --region us-east-1
aws dynamodb wait table-not-exists --table-name MultiTenantSaaSData --region us-east-1
```

---

## 5. Cấu trúc thư mục (Tuần 1)
```text
cloud-multitenant-saas/
├── docs/
│   ├── architecture.md          # Nghiên cứu dịch vụ, thiết kế DynamoDB, JWT, bảo mật & Cost Model
│   ├── architecture-diagram.png # Sơ đồ kiến trúc (phân biệt phần đã làm Tuần 1 và kế hoạch Tuần 2–3)
│   ├── evidence/week1/          # Ảnh chụp minh chứng triển khai & kiểm thử trên AWS
│   └── BaoCaoTuan1.docx         # Báo cáo tiến độ & Worklog Tuần 1
├── scripts/
│   ├── week1_setup.sh           # Script khởi tạo hạ tầng nền tảng (S3, DynamoDB, Tags)
│   └── week1_verify.sh          # Script kiểm tra tự động cấu hình hạ tầng Tuần 1
├── .gitattributes
├── .gitignore
└── README.md
```
