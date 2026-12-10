# Thiết kế Kiến trúc — Serverless Multi-Tenant SaaS (Tuần 1)

## 1. Nghiên cứu và lựa chọn dịch vụ AWS

| Dịch vụ AWS | Vai trò trong hệ thống | Lý do lựa chọn & Tuân thủ Learner Lab |
|---|---|---|
| **Amazon API Gateway (REST API v1)** | Cổng giao tiếp HTTPS duy nhất, quản lý API Keys, Usage Plans (`FREE` / `PRO`), Throttling (`429`) và kích hoạt Lambda Authorizer. | Bắt buộc dùng **REST API v1** (vì HTTP API v2 không hỗ trợ API Keys & Usage Plans). Không cần cấu hình máy chủ Reverse Proxy. |
| **AWS Lambda (Python 3.12)** | Thực thi 3 hàm không máy chủ: `AuthFunction` (cấp JWT), `AuthorizerFunction` (verify JWT & gắn tenant context), `ItemsFunction` (CRUD cô lập & metering). | Chi phí nhàn rỗi bằng `0 USD`, co giãn tự động. Thực thi dưới quyền `LabRole` có sẵn (`arn:aws:iam::<ACCOUNT_ID>:role/LabRole`). |
| **Amazon DynamoDB** | Lưu trữ dữ liệu đa khách hàng theo mô hình **Pool (Single-Table)** với `PAY_PER_REQUEST`. | Tốc độ đọc/ghi đơn mili-giây, trả về `ConsumedCapacity` (RCU/WCU) phục vụ tính chi phí chính xác cho từng tenant. |
| **Amazon CloudWatch** | Thu thập Structured JSON Logs (`TENANT_USAGE`), trực quan hóa Dashboard, đặt Alarms (`4XXError`, `Errors`) và chạy Logs Insights. | Phục vụ cả giám sát vận hành lẫn trích xuất dữ liệu tính **Per-Tenant Cost Report**. |
| **Amazon S3** | Lưu trữ gói mã nguồn Lambda `.zip` phục vụ triển khai CloudFormation và lưu dữ liệu/static demo. | Bền vững 11 số 9, chi phí rất thấp trong Free Tier, gắn đủ tag `Project`/`Owner`/`Environment`. |

---

## 2. Sơ đồ kiến trúc tổng thể

![Sơ đồ kiến trúc tổng thể](architecture-diagram.png)

### Luồng xử lý chính:
1. **Đăng nhập (`POST /auth/login`):** Client gửi `tenant_id`, `username`, `password`. `AuthFunction` kiểm tra mật khẩu băm `PBKDF2-SHA256` trong DynamoDB và tự ký **HS256 JWT** *(không dùng Cognito)*.
2. **Xác thực & Gắn ngữ cảnh (`TOKEN Lambda Authorizer`):** Ở các route được bảo vệ (`/items`, `/items/{itemId}`, `/tenant/usage`), API Gateway gọi `AuthorizerFunction` để xác thực JWT, đối chiếu trạng thái `ACTIVE` của tenant trong DynamoDB và gắn `tenantId`, `plan`, `maxItems`, `expectedApiKeyId` vào `requestContext.authorizer`.
3. **Giới hạn theo gói (`Usage Plans & API Keys`):** API Gateway kiểm tra header `x-api-key` theo từng gói (`FREE`: 2 req/s, burst 5, 100 req/ngày; `PRO`: 50 req/s, burst 100, 10.000 req/ngày). Vượt ngưỡng sẽ trả về `HTTP 429 Too Many Requests`.
4. **Cô lập dữ liệu & Chống mượn API Key (`ItemsFunction`):**
   - Kiểm tra `apiKeyId` thực tế phải khớp với `expectedApiKeyId` của tenant (ngăn tenant `FREE` dùng ké API Key của tenant `PRO`).
   - Mọi thao tác DynamoDB đều khóa cứng Partition Key `PK = TENANT#<tenant_id>` từ Authorizer Context, bỏ qua mọi `tenant_id` giả mạo từ payload/query.
5. **Đo lường chi phí (`CloudWatch Logs Insights`):** Mỗi request ghi log JSON gồm `tenant_id`, `plan`, `duration_ms`, `memory_mb`, `dynamodb_rcu`, `dynamodb_wcu` để tổng hợp báo cáo chi phí từng tenant.

---

## 3. Thiết kế mô hình dữ liệu DynamoDB (Pool Model)

- **Tên bảng:** `MultiTenantSaaSData`
- **Chế độ thanh toán:** `PAY_PER_REQUEST` (On-Demand)
- **Khóa chính:** `PK` (Partition Key - String), `SK` (Sort Key - String)

| Thực thể | `PK` | `SK` | Thuộc tính chính |
|---|---|---|---|
| **Tenant Metadata** | `TENANT#<tenant_id>` | `METADATA` | `tenant_id`, `name`, `plan` (`FREE` \| `PRO`), `api_key_id`, `max_items`, `status`, `created_at` |
| **Tài khoản người dùng** | `TENANT#<tenant_id>` | `USER#<username>` | `username`, `password_hash`, `salt`, `role` (`ADMIN` \| `MEMBER`) |
| **Dữ liệu nghiệp vụ** | `TENANT#<tenant_id>` | `ITEM#<item_id>` | `item_id`, `title`, `content`, `status`, `created_by`, `created_at`, `updated_at` |
| **Thống kê ngày** | `TENANT#<tenant_id>` | `USAGE#<YYYY-MM-DD>` | `request_count`, `rcu_total`, `wcu_total`, `duration_ms_total` |

---

## 4. Ràng buộc AWS Academy Learner Lab
- **Region:** `us-east-1` (N. Virginia) hoặc `us-west-2` (Oregon).
- **IAM:** Tuyệt đối không tạo IAM User/Role mới; chỉ dùng `LabRole`.
- **Không dùng Cognito:** Tự triển khai chuẩn JWT HS256 bằng thư viện chuẩn Python (`hmac`, `hashlib`, `base64`).
- **Tag chuẩn trên mọi tài nguyên:** `Project=MultiTenantSaaS`, `Owner=24110343`, `Environment=Development`.
