# H3 — Chọn kỹ năng theo ngân sách giờ

**Giả thuyết:** chọn kỹ năng theo gain/cost (greedy) hoặc nghiệm tối ưu knapsack cho mức tăng coverage trên JD held-out lớn hơn chọn theo tần suất, ở cùng ngân sách giờ.

- Dữ liệu: 16 role đủ mẫu, 480 hồ sơ mô phỏng (lấy từ JD train), tách train/held-out theo `duplicate_cluster_id`.
- Vi phạm ngân sách: **0** trên 9600 lần chọn.
- Giờ học là **giả định** (`learning_cost_assumptions.v1`), nên kết luận là về thuật toán dưới giả định đó.

## Kết quả theo ngân sách (điểm % coverage held-out)

| Ngân sách | Frequency | Gain only | Greedy | Exact | Exact − Frequency (CI 95%) | Thắng/Hoà/Thua | H3 |
|---:|---:|---:|---:|---:|---|---|---|
| 8h | +4.45 | +4.38 | +4.25 | +4.40 | -0.05 [-0.10, -0.01] | 33/390/57 | not_supported |
| 16h | +12.85 | +12.96 | +12.93 | +12.98 | +0.14 [+0.04, +0.24] | 67/260/153 | supported |
| 24h | +20.84 | +20.47 | +21.34 | +21.53 | +0.68 [+0.52, +0.86] | 97/350/33 | supported |
| 40h | +25.38 | +25.31 | +26.07 | +26.28 | +0.91 [+0.73, +1.11] | 190/208/82 | supported |
| 80h | +35.19 | +34.38 | +36.28 | +36.67 | +1.48 [+1.21, +1.76] | 230/181/69 | supported |

## Ablation: mọi kỹ năng cùng 20 giờ

Khi chi phí như nhau, lợi thế còn lại chỉ đến từ việc dùng gain thật thay cho tần suất.

| Ngân sách | Exact − Frequency (CI 95%) | H3 |
|---:|---|---|
| 8h | +0.00 [+0.00, +0.00] | inconclusive |
| 16h | +0.00 [+0.00, +0.00] | inconclusive |
| 24h | +0.05 [-0.08, +0.18] | inconclusive |
| 40h | -0.16 [-0.29, -0.04] | not_supported |
| 80h | -0.08 [-0.22, +0.06] | inconclusive |

## Theo role (ngân sách 24h)

| Role | Frequency | Exact | Chênh |
|---|---:|---:|---:|
| Fullstack | +4.03 | +9.56 | +5.53 |
| Backend | +9.02 | +10.83 | +1.81 |
| Business Analyst | +34.90 | +36.59 | +1.69 |
| Embedded | +13.97 | +15.24 | +1.27 |
| Mobile | +17.98 | +18.40 | +0.42 |
| Frontend | +13.73 | +13.96 | +0.23 |
| Cybersecurity | +14.58 | +14.69 | +0.10 |
| Data Analyst/BI | +38.77 | +38.82 | +0.06 |
| Data Scientist | +8.80 | +8.83 | +0.03 |
| AI/ML Engineer | +6.26 | +6.28 | +0.02 |
| Cloud | +8.34 | +8.34 | +0.00 |
| DevOps/SRE | +9.26 | +9.26 | +0.00 |
| UI/UX | +84.76 | +84.75 | -0.00 |
| System/Network/IT Support | +21.88 | +21.86 | -0.03 |
| QA/Testing | +31.67 | +31.57 | -0.10 |
| Data Engineer | +15.58 | +15.44 | -0.13 |

## Giới hạn

- Hồ sơ người dùng là mô phỏng từ JD, chưa phải hồ sơ sinh viên thật.
- Số giờ học theo loại kỹ năng là giả định của nhóm; chưa có nguồn kiểm chứng.
- Chưa có dữ liệu tiên quyết được kiểm chứng nên không đánh giá dependency-aware optimization.
- Coverage là độ bao phủ kỹ năng được nhắc trong JD, không phải năng lực hay xác suất trúng tuyển.
