# Serverless Multi-Tenant SaaS Backend with Per-Tenant Data Isolation

- **Học phần:** Điện toán đám mây (Cloud Computing) — Đợt 2, HK1 2026–2027 (HCMUTE)
- **Giảng viên hướng dẫn (GVHD):** TS. Huỳnh Xuân Phụng
- **Sinh viên thực hiện:** Nguyễn Phước Thọ — MSSV: `24110343` (Nhóm 1 thành viên)
- **GitHub Repository:** `https://github.com/shinn1603/cloud-multitenant-saas`
- **Môi trường triển khai:** AWS Academy Learner Lab (`us-east-1`, IAM `LabRole`)

---

## 1. Mục tiêu đề tài
Thiết kế và triển khai một backend SaaS đa khách hàng (**Multi-Tenant Pool Model**) trên nền tảng AWS Serverless, đảm bảo:
1. **Không sử dụng Amazon Cognito:** Tự phát hành và xác thực JWT (`HS256`) thông qua Lambda Authorizer.
2. **Cô lập dữ liệu theo từng Tenant (Per-Tenant Data Isolation):** Khóa chặt truy vấn DynamoDB theo Partition Key `PK = TENANT#<tenant_id>` từ Authorizer Context, ngăn chặn hoàn toàn truy cập chéo và giả mạo `tenant_id`.
3. **Giới hạn theo gói dịch vụ (Plan-Based Usage Limits):** Cấu hình API Gateway REST API **Usage Plans & API Keys** phân tầng (`FREE` vs `PRO`) kết hợp kiểm soát hạn mức lưu trữ trong Lambda.
4. **Đo lường & Báo cáo chi phí theo Tenant (Per-Tenant Cost Report):** Ghi Structured JSON Logs (`tenant_id`, `plan`, `duration_ms`, `dynamodb_rcu`, `dynamodb_wcu`) vào CloudWatch Logs và truy vấn qua CloudWatch Logs Insights.

---

## 2. Tuân thủ ràng buộc AWS Academy Learner Lab
- **Region:** Chỉ sử dụng `us-east-1` (hoặc `us-west-2`).
- **IAM Role:** Không tạo IAM User/Role mới; sử dụng sẵn `arn:aws:iam::<ACCOUNT_ID>:role/LabRole`.
- **Dịch vụ cốt lõi:** `Amazon API Gateway (REST API v1)`, `AWS Lambda (Python 3.12)`, `Amazon DynamoDB`, `Amazon CloudWatch` *(và `Amazon S3` phục vụ lưu trữ gói triển khai/static demo)*.
- **Gắn thẻ tài nguyên (Tagging):** Mọi tài nguyên đều gắn đủ 3 thẻ chuẩn:
  - `Project = MultiTenantSaaS`
  - `Owner = 24110343`
  - `Environment = Development`

---

## 3. Lộ trình thực hiện 4 tuần
- **Tuần 1:** Nghiên cứu dịch vụ, thiết kế kiến trúc & sơ đồ hệ thống, khởi tạo hạ tầng nền tảng (S3, DynamoDB table, kiểm tra `LabRole`, gắn Tags) và công cụ kiểm tra tự động.
- **Tuần 2:** Triển khai Auth Lambda (self-issued JWT), Lambda Authorizer, CRUD Business Lambda cô lập theo tenant, cấu hình Usage Plans & API Keys.
- **Tuần 3:** Tích hợp IaC (CloudFormation), kiểm thử bảo mật cross-tenant & throttling `429`, thiết lập CloudWatch Dashboard/Alarms và Per-Tenant Cost Report.
- **Tuần 4:** Kiểm thử tổng thể, tối ưu & dọn dẹp tài nguyên, đối soát chi phí cuối kỳ, hoàn thiện báo cáo tổng kết và video demo.

---

## 4. Cấu trúc thư mục (Tuần 1)
```text
cloud-multitenant-saas/
├── docs/
│   ├── architecture.md          # Nghiên cứu dịch vụ, thiết kế DynamoDB, JWT & Cost model
│   ├── architecture-diagram.png # Sơ đồ kiến trúc tổng thể hệ thống
│   ├── evidence/week1/          # Ảnh chụp minh chứng triển khai & kiểm thử trên AWS
│   └── BaoCaoTuan1.docx         # Báo cáo tiến độ & Worklog Tuần 1
├── scripts/
│   ├── week1_setup.sh           # Script khởi tạo hạ tầng nền tảng (S3, DynamoDB, Tags)
│   └── week1_verify.sh          # Script kiểm tra tự động cấu hình hạ tầng Tuần 1
├── .gitignore
└── README.md
```
