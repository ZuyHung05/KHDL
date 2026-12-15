# H3 — Chọn kỹ năng theo ngân sách giờ

**Giả thuyết:** chọn kỹ năng theo gain/cost (greedy) hoặc nghiệm tối ưu knapsack cho mức tăng coverage trên JD held-out lớn hơn chọn theo tần suất, ở cùng ngân sách giờ.

- Dữ liệu: 16 role đủ mẫu, 480 hồ sơ mô phỏng (lấy từ JD train), tách train/held-out theo `duplicate_cluster_id`.
- Vi phạm ngân sách: **0** trên 9600 lần chọn.
- Giờ học là **giả định** (`learning_cost_assumptions.v1`), nên kết luận là về thuật toán dưới giả định đó.

## Kết quả theo ngân sách (điểm % coverage held-out)

| Ngân sách | Frequency | Gain only | Greedy | Exact | Exact − Frequency (CI 95%) | Thắng/Hoà/Thua | H3 |
|---:|---:|---:|---:|---:|---|---|---|
| 8h | +4.56 | +4.37 | +4.27 | +4.40 | -0.16 [-0.24, -0.08] | 32/391/57 | not_supported |
| 16h | +12.69 | +12.78 | +12.91 | +12.84 | +0.14 [+0.04, +0.25] | 76/259/145 | supported |
| 24h | +20.37 | +19.40 | +20.81 | +20.98 | +0.61 [+0.45, +0.79] | 99/332/49 | supported |
| 40h | +24.80 | +24.52 | +25.65 | +25.76 | +0.96 [+0.77, +1.15] | 197/201/82 | supported |
| 80h | +35.03 | +34.33 | +36.26 | +36.50 | +1.46 [+1.18, +1.76] | 223/194/63 | supported |

## Ablation: mọi kỹ năng cùng 20 giờ

Khi chi phí như nhau, lợi thế còn lại chỉ đến từ việc dùng gain thật thay cho tần suất.

| Ngân sách | Exact − Frequency (CI 95%) | H3 |
|---:|---|---|
| 8h | +0.00 [+0.00, +0.00] | inconclusive |
| 16h | +0.00 [+0.00, +0.00] | inconclusive |
| 24h | -0.10 [-0.23, +0.03] | inconclusive |
| 40h | -0.36 [-0.52, -0.21] | not_supported |
| 80h | -0.16 [-0.29, -0.03] | not_supported |

## Theo role (ngân sách 24h)

| Role | Frequency | Exact | Chênh |
|---|---:|---:|---:|
| Fullstack | +3.85 | +9.37 | +5.52 |
| Business Analyst | +35.32 | +37.01 | +1.69 |
| Embedded | +12.43 | +13.58 | +1.15 |
| Backend | +9.38 | +10.47 | +1.09 |
| Mobile | +16.04 | +16.70 | +0.66 |
| Frontend | +13.92 | +14.13 | +0.21 |
| Cybersecurity | +15.98 | +16.16 | +0.18 |
| Data Analyst/BI | +32.95 | +33.07 | +0.12 |
| System/Network/IT Support | +22.77 | +22.81 | +0.04 |
| Cloud | +8.34 | +8.34 | +0.00 |
| Data Scientist | +9.12 | +9.12 | +0.00 |
| DevOps/SRE | +9.45 | +9.45 | +0.00 |
| UI/UX | +85.03 | +85.03 | +0.00 |
| AI/ML Engineer | +5.93 | +5.87 | -0.06 |
| Data Engineer | +13.91 | +13.61 | -0.30 |
| QA/Testing | +31.44 | +30.95 | -0.48 |

## Giới hạn

- Hồ sơ người dùng là mô phỏng từ JD, chưa phải hồ sơ sinh viên thật.
- Số giờ học theo loại kỹ năng là giả định của nhóm; chưa có nguồn kiểm chứng.
- Chưa có dữ liệu tiên quyết được kiểm chứng nên không đánh giá dependency-aware optimization.
- Coverage là độ bao phủ kỹ năng được nhắc trong JD, không phải năng lực hay xác suất trúng tuyển.
