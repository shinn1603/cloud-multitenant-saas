# Nhật ký công việc Tuần 1 (Worklog) & Khai báo sử dụng AI

- **Đề tài:** Serverless Multi-Tenant SaaS Backend with Per-Tenant Data Isolation
- **Thực hiện:** Nguyễn Phước Thọ — MSSV: `24110343`
- **GVHD:** TS. Huỳnh Xuân Phụng
- **Thời gian:** `01/12/2026 – 11/12/2026`
- **Môi trường AWS:** AWS Academy Learner Lab — Region: `us-east-1` — IAM: `LabRole`
- **Kho lưu trữ GitHub:** https://github.com/shinn1603/cloud-multitenant-saas

---

## 1. Nhật ký công việc Tuần 1 (Appendix A)

| Ngày | Công việc thực hiện | Số giờ | Dịch vụ / Tài nguyên | Minh chứng | Vấn đề & cách khắc phục |
|---|---|---:|---|---|---|
| `01/12` | Đọc yêu cầu đề tài và các ràng buộc AWS Academy Learner Lab. | 1.5 | API Gateway, Lambda, DynamoDB, CloudWatch | Ghi chú cá nhân; chưa tạo repo Git | Lưu ý không dùng Cognito và giới hạn tối đa 10 Lambda chạy đồng thời. |
| `04/12` | Tìm hiểu API Gateway REST v1 Usage Plans, Lambda Authorizer và phác thảo cấu trúc bảng Pool DynamoDB. | 2.0 | REST API v1, DynamoDB On-Demand | Bản nháp thiết kế; tổng hợp lên Git ngày 10/12 tại `02c8330` | Chọn REST API v1 thay cho HTTP API v2 để hỗ trợ Usage Plans và API Keys. |
| `08/12` | Phác thảo sơ đồ kiến trúc tổng thể và chuẩn bị kịch bản dựng S3, DynamoDB cho Tuần 1. | 1.5 | Kiến trúc tổng thể | Bản nháp sơ đồ; hoàn thiện và commit ngày 10/12 tại `02c8330`, `4193eab` | Phân rõ phần đã dựng Tuần 1 và phần kế hoạch Tuần 2–3, thống nhất luồng API Key. |
| `10/12` | Khởi tạo repo GitHub, hoàn thiện script setup/verify/cleanup, chạy tạo S3/DynamoDB trên CloudShell và lưu 4 ảnh minh chứng. | 3.5 | Amazon S3, DynamoDB, IAM LabRole | `02c8330`, `416c0c9`, `49f9167`, `54b2b09`, `51d4f7f`, `1427ef9`, `19d5e68`, `fece443` | Bản đầu `416c0c9` (`13:21`) và bản sửa `49f9167` (`13:22`) rà soát local trước khi commit; bổ sung `51d4f7f` lúc `14:59` sau khi tham khảo repo `toni18106`; thêm `week1_cleanup.sh` lúc `19:40`. |
| `11/12` | Chuẩn hóa lại cấu trúc repo theo quy định nộp Markdown: gỡ file `.docx`, di chuyển ảnh về `evidence/week1/` và cập nhật báo cáo Markdown trực tiếp. | 0.5 | GitHub Repository, Markdown | `evidence/week1/`, `docs/worklog-week1.md` | Tuân thủ quy cách nộp Tuần 1: không đính kèm/lưu `.docx`, toàn bộ báo cáo trình bày bằng Markdown. |
| **Tổng** | **Hoàn thành các mục tiêu Tuần 1** | **9.0** | **—** | **—** | **Đạt tối thiểu 8.0 giờ/tuần** |

---

## 2. Minh chứng ảnh chụp AWS (Tuần 1)
1. [01-setup-cloudshell.png](../evidence/week1/01-setup-cloudshell.png) — Kết quả chạy `scripts/week1_setup.sh` trên AWS CloudShell (`Account ID: 010516407829`, `us-east-1`, `Timestamp: 2026-12-10 17:59:53 +0700`, chống tạo trùng `[SKIP]`).
2. [02-console-dynamodb.png](../evidence/week1/02-console-dynamodb.png) — Bảng DynamoDB `MultiTenantSaaSData` (`PK`/`SK`, `On-demand`, `Active`) trên AWS Console.
3. [03-console-s3.png](../evidence/week1/03-console-s3.png) — S3 Bucket `saas-artifacts-010516407829-us-east-1` (`us-east-1`, `Bucket Versioning: Enabled`) trên AWS Console.
4. [04-verify-cloudshell.png](../evidence/week1/04-verify-cloudshell.png) — Kết quả chạy `scripts/week1_verify.sh` đạt `PASS=9 | FAIL=0` (`Timestamp: 2026-12-10 18:15:06 +0700`).

---

## 3. Khai báo sử dụng công cụ AI (Appendix B)

| Phần công việc | Công cụ AI | Nội dung tham khảo / hỗ trợ | Cách em kiểm tra và chỉnh sửa |
|---|---|---|---|
| Kiến trúc & tài liệu thiết kế | Antigravity (Google Gemini) | Tra cứu thiết kế Single-Table DynamoDB, cách ly logic tầng ứng dụng và luồng JWT không dùng Cognito. | Đối chiếu yêu cầu đề tài và giới hạn `LabRole` của Learner Lab, chọn REST API v1 và tự chỉnh sơ đồ phân biệt phần đã làm và kế hoạch. |
| `scripts/week1_setup.sh` & `week1_cleanup.sh` | Antigravity (Google Gemini) | Sinh khung lệnh AWS CLI khởi tạo S3, DynamoDB và xóa object versions khi dọn dẹp. | Lưu riêng bản nháp `416c0c9`, bổ sung kiểm tra Region/`LabRole`/idempotency ở `49f9167`, thêm `AWS_PAGER=''`, Block Public Access và Versioning lúc `14:59` ở `51d4f7f`, và viết script `week1_cleanup.sh` ở `fece443`. |
| `scripts/week1_verify.sh` | Antigravity (Google Gemini) | Tra cứu cú pháp AWS CLI kiểm tra cấu hình bảo mật S3, thẻ Tag và trạng thái bảng DynamoDB. | Chạy trực tiếp trên AWS CloudShell đạt `PASS=9 | FAIL=0` và đối chiếu kết quả trên AWS Console. |
| Báo cáo & Worklog Tuần 1 (Markdown) | Antigravity (Google Gemini) | Hỗ trợ chuẩn hóa bố cục Markdown, bảng Worklog 6 cột và khai báo AI theo Rubric. | Tự rà soát toàn bộ thông số thực tế, đối chiếu mốc giờ Git history, chèn link minh chứng `evidence/week1/` và loại bỏ file `.docx` theo đúng quy định nộp. |
