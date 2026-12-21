# H3 — Chọn kỹ năng theo ngân sách giờ

**Giả thuyết:** chọn kỹ năng theo gain/cost (greedy) hoặc nghiệm tối ưu knapsack cho mức tăng coverage trên JD held-out lớn hơn chọn theo tần suất, ở cùng ngân sách giờ.

- Dữ liệu: 16 role đủ mẫu, 480 hồ sơ mô phỏng (lấy từ JD train), tách train/held-out theo `duplicate_cluster_id`.
- Vi phạm ngân sách: **0** trên 9600 lần chọn.
- Giờ học là trung vị thời lượng công bố của khóa học (`learning_hours.v2`), không phải thời gian thành thạo.

## Kết quả theo ngân sách (điểm % coverage held-out)

| Ngân sách | Frequency | Gain only | Greedy | Exact | Exact − Frequency (CI 95%) | Thắng/Hoà/Thua | H3 |
|---:|---:|---:|---:|---:|---|---|---|
| 8h | +5.10 | +5.10 | +5.03 | +5.11 | +0.00 [-0.03, +0.04] | 17/432/31 | inconclusive |
| 16h | +14.82 | +14.17 | +14.42 | +14.71 | -0.11 [-0.20, -0.02] | 93/332/55 | not_supported |
| 24h | +20.43 | +20.29 | +20.09 | +20.58 | +0.14 [-0.01, +0.29] | 95/319/66 | inconclusive |
| 40h | +29.65 | +29.23 | +29.27 | +29.87 | +0.22 [-0.07, +0.50] | 197/189/94 | inconclusive |
| 80h | +44.51 | +44.39 | +45.16 | +45.58 | +1.07 [+0.86, +1.27] | 234/146/100 | supported |

## Ablation: mọi kỹ năng cùng 20 giờ

Khi chi phí như nhau, lợi thế còn lại chỉ đến từ việc dùng gain thật thay cho tần suất.

| Ngân sách | Exact − Frequency (CI 95%) | H3 |
|---:|---|---|
| 8h | +0.00 [+0.00, +0.00] | inconclusive |
| 16h | +0.00 [+0.00, +0.00] | inconclusive |
| 24h | -0.07 [-0.14, -0.01] | not_supported |
| 40h | +0.07 [-0.10, +0.24] | inconclusive |
| 80h | +0.08 [-0.20, +0.35] | inconclusive |

## Theo role (ngân sách 24h)

| Role | Frequency | Exact | Chênh |
|---|---:|---:|---:|
| Business Analyst | +16.22 | +17.48 | +1.27 |
| Fullstack | +9.59 | +10.53 | +0.94 |
| Data Scientist | +22.84 | +23.67 | +0.84 |
| System/Network/IT Support | +27.44 | +28.12 | +0.68 |
| Backend | +11.97 | +12.42 | +0.45 |
| DevOps/SRE | +19.40 | +19.68 | +0.28 |
| Embedded | +29.68 | +29.92 | +0.24 |
| Cloud | +21.48 | +21.65 | +0.18 |
| UI/UX | +27.73 | +27.81 | +0.08 |
| AI/ML Engineer | +22.04 | +22.11 | +0.07 |
| Mobile | +16.06 | +16.09 | +0.03 |
| Data Analyst/BI | +19.99 | +19.99 | +0.00 |
| Frontend | +17.42 | +17.42 | +0.00 |
| QA/Testing | +20.73 | +20.57 | -0.16 |
| Cybersecurity | +21.90 | +20.89 | -1.01 |
| Data Engineer | +22.47 | +20.86 | -1.61 |

## Giới hạn

- Hồ sơ người dùng là mô phỏng từ JD, chưa phải hồ sơ sinh viên thật.
- Số giờ là độ dài khóa học, chưa đối chiếu với thời gian học thật; kỹ năng ít khóa học dùng trung vị của nhóm.
- Chưa có dữ liệu tiên quyết được kiểm chứng nên không đánh giá dependency-aware optimization.
- Coverage là độ bao phủ kỹ năng được nhắc trong JD, không phải năng lực hay xác suất trúng tuyển.
