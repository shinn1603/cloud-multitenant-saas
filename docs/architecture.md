# Thiết kế Kiến trúc — Serverless Multi-Tenant SaaS (Tuần 1)

## 1. Nghiên cứu và lựa chọn dịch vụ AWS

| Dịch vụ AWS | Vai trò trong hệ thống | Lý do lựa chọn & Tuân thủ Learner Lab | Trạng thái |
|---|---|---|---|
| **Amazon API Gateway (REST API v1)** | Cổng giao tiếp HTTPS duy nhất; xác thực `x-api-key`, áp dụng Usage Plans (`FREE` / `PRO`), giới hạn lưu lượng (`429`) và kích hoạt Lambda Authorizer. | Bắt buộc dùng **REST API v1** (vì HTTP API v2 không hỗ trợ API Keys & Usage Plans). Không cần quản lý máy chủ proxy. | Kế hoạch Tuần 2–3 |
| **AWS Lambda (Python 3.12)** | Thực thi `AuthFunction` (cấp JWT), `AuthorizerFunction` (verify JWT & gắn tenant context), `ItemsFunction` (CRUD cô lập & metering). | Chi phí nhàn rỗi bằng `0 USD`, chạy dưới quyền `LabRole` có sẵn. Tuân thủ giới hạn tối đa `10` concurrent executions. | Kế hoạch Tuần 2–3 |
| **Amazon DynamoDB** | Lưu trữ dữ liệu đa khách hàng theo mô hình **Pool (Single-Table)** với `PAY_PER_REQUEST`. | Tốc độ đọc/ghi đơn mili-giây, trả về `ConsumedCapacity` (RCU/WCU) phục vụ tính chi phí theo tenant. | **Đã dựng Tuần 1** |
| **Amazon CloudWatch** | Thu thập Structured JSON Logs (`TENANT_USAGE`), Dashboard, Alarms (`4XXError`, `Errors`) và chạy Logs Insights. | Phục vụ giám sát vận hành và trích xuất dữ liệu cho **Per-Tenant Cost Report**. | Kế hoạch Tuần 3 |
| **Amazon S3** | Lưu trữ gói mã nguồn Lambda `.zip` phục vụ CloudFormation và giao diện Demo tĩnh. | Bật Block Public Access, SSE-S3 `AES256`, Versioning và gắn đủ 3 Tags chuẩn. | **Đã dựng Tuần 1** |

---

## 2. Sơ đồ kiến trúc tổng thể

![Sơ đồ kiến trúc tổng thể](architecture-diagram.png)

### Luồng xử lý mục tiêu:
1. **Đăng nhập (`POST /auth/login`):** Client gửi `tenant_id`, `username`, `password`. `Auth Lambda` kiểm tra mật khẩu băm `PBKDF2-SHA256` trong DynamoDB và tự ký **HS256 JWT** *(không dùng Cognito)*.
2. **Xác thực API Key & Usage Plan (API Gateway):** API Gateway REST API v1 chịu trách nhiệm kiểm tra header `x-api-key` hợp lệ và ép giới hạn tốc độ theo gói (`FREE`: 2 req/s, burst 5, 100 req/ngày; `PRO`: 50 req/s, burst 100, 10.000 req/ngày; vượt ngưỡng trả về `HTTP 429`).
3. **Xác thực JWT & Gắn ngữ cảnh (`Lambda Authorizer`):** API Gateway gọi `Authorizer` xác thực chữ ký JWT, đối chiếu trạng thái `ACTIVE` của tenant trong DynamoDB và gắn `tenantId`, `plan`, `maxItems`, `expectedApiKeyId` vào `requestContext.authorizer`.
4. **Cách ly dữ liệu logic ở tầng ứng dụng (`Items Lambda`):**
   - Đối chiếu `requestContext.identity.apiKeyId` (do API Gateway truyền xuống) với `expectedApiKeyId` của tenant để chống trường hợp tenant gói `FREE` mượn API Key của gói `PRO`.
   - Mọi thao tác DynamoDB đều ép Partition Key `PK = TENANT#<tenant_id>` từ Authorizer Context, bỏ qua mọi `tenant_id` client gửi trong payload/query.
5. **Đo lường chi phí (`CloudWatch Logs Insights`):** Mỗi request ghi log JSON gồm `tenant_id`, `plan`, `duration_ms`, `memory_mb`, `dynamodb_rcu`, `dynamodb_wcu` để tổng hợp báo cáo chi phí từng tenant.

### Vì sao chọn cách ly logic (Pool) thay vì cách ly IAM theo từng Tenant?
- Trong AWS Academy Learner Lab, tài khoản sinh viên **không được phép tạo mới IAM Role hoặc IAM Policy** mà bắt buộc dùng chung `LabRole`. Vì vậy không thể triển khai mô hình Token Vending Machine (cấp IAM Session Policy động giới hạn `dynamodb:LeadingKeys` theo từng tenant ở tầng IAM).
- Thay vào đó, hệ thống áp dụng **cách ly logic chặt chẽ ở tầng ứng dụng** (Lambda Authorizer + Data Access Layer khóa cứng `PK = TENANT#<id>`), đảm bảo vừa phù hợp ràng buộc `LabRole` vừa giữ chi phí cố định ở mức tối thiểu.

---

## 3. Thiết kế mô hình dữ liệu DynamoDB (Pool Model)

- **Tên bảng:** `MultiTenantSaaSData` *(đã khởi tạo ở Tuần 1)*
- **Chế độ thanh toán:** `PAY_PER_REQUEST` (On-Demand)
- **Khóa chính:** `PK` (Partition Key - String), `SK` (Sort Key - String)

| Thực thể | `PK` | `SK` | Thuộc tính chính |
|---|---|---|---|
| **Tenant Metadata** | `TENANT#<tenant_id>` | `METADATA` | `tenant_id`, `name`, `plan` (`FREE` \| `PRO`), `api_key_id`, `max_items`, `status`, `created_at` |
| **Tài khoản người dùng** | `TENANT#<tenant_id>` | `USER#<username>` | `username`, `password_hash`, `salt`, `role` (`ADMIN` \| `MEMBER`) |
| **Dữ liệu nghiệp vụ** | `TENANT#<tenant_id>` | `ITEM#<item_id>` | `item_id`, `title`, `content`, `status`, `created_by`, `created_at`, `updated_at` |
| **Thống kê ngày** | `TENANT#<tenant_id>` | `USAGE#<YYYY-MM-DD>` | `request_count`, `rcu_total`, `wcu_total`, `duration_ms_total` |

---

## 4. Tính sẵn sàng, Bảo mật và Tuân thủ Learner Lab

- **Tính sẵn sàng (Availability):** API Gateway, AWS Lambda và DynamoDB đều là dịch vụ Serverless được AWS vận hành tự động trên nhiều Availability Zone (Multi-AZ) trong `us-east-1`, đảm bảo hệ thống vẫn chịu lỗi tốt mà không cần dựng cụm EC2/ALB thủ công.
- **Giới hạn Lambda Concurrency:** Learner Lab giới hạn tối đa `10` Lambda concurrent executions. Việc cấu hình `BurstLimit = 5` trên API Gateway cho gói `FREE` giúp chặn bớt traffic dư ở tầng biên trước khi chạm tới Lambda; khi kiểm thử tải ở Tuần 3 cần giới hạn số luồng song song `<= 8` để không chạm ngưỡng giới hạn của Lab.
- **Quản lý Secret & IaC (Kế hoạch Tuần 2–3):** Khóa bí mật ký `HS256` JWT tuyệt đối không đặt cố định (hardcode) trong mã nguồn hay Git; ở bước tích hợp IaC bằng **AWS CloudFormation** (Tuần 3), `JWT_SECRET` sẽ được lưu bảo mật trong **AWS Systems Manager Parameter Store (`SecureString`) hoặc AWS Secrets Manager** và truyền qua tham số an toàn.
- **Ràng buộc Region & Tag:** Chỉ chạy ở `us-east-1`/`us-west-2`, sử dụng `LabRole` và gắn đủ 3 thẻ Tag chuẩn `Project=MultiTenantSaaS`, `Owner=24110343`, `Environment=Development`.

---

## 5. Mô hình chi phí (Cost Model & Per-Tenant Cost Report)

- **Chi phí hạ tầng nền tảng Tuần 1:** Dùng bảng DynamoDB chế độ `PAY_PER_REQUEST` (On-Demand, không tốn phí khi chưa có request) và 1 S3 Bucket rỗng nên chi phí phát sinh ở mức gần như `$0.00`.
- **Công thức ước tính chi phí từng Tenant (tham khảo đơn giá `us-east-1`):**
  - **API Gateway REST API:** `requests * ($3.50 / 1,000,000)`
  - **AWS Lambda:** `requests * ($0.20 / 1,000,000) + (memory_mb / 1024) * (duration_ms / 1000) * $0.0000166667`
  - **Amazon DynamoDB (On-Demand):** `rcu * ($0.25 / 1,000,000) + wcu * ($1.25 / 1,000,000)`
- Ở Tuần 3, mỗi request tại `Items Lambda` sẽ ghi structured log lên CloudWatch Logs để truy vấn qua **CloudWatch Logs Insights** và xuất bảng phân bổ chi phí theo từng `tenant_id`.
