# Báo cáo Person 2 — Role & Market Analyst (M03, M05, M07, H2)

## 1. Dữ liệu & Taxonomy mở
- Nguồn JD: `/Users/macbook/Documents/Code/KHDL/datasets/eligible_jds.csv` (tổng **14,999** JD eligible; đại diện **15,435** bản ghi gốc trước dedup).
- Taxonomy nghề: phiên bản `1.0.0` (17 nghề trong catalog; không khóa cứng 4 nghề).
- Từ điển kỹ năng: `dictionary` (phiên bản `0.1.0`).
- Số JD trích xuất được ≥ 1 kỹ năng (`|J+|`): **9,564/14,999** (thiếu kỹ năng: 36.24%).
- Ngưỡng đủ mẫu so sánh: `|J+| >= 30` → **16** nghề đủ mẫu, **1** nghề gắn nhãn `insufficient_data`.

## 2. M03 — Đánh giá phân loại nghề
- Số JD chưa rõ nghề (`unknown`): **7,249** (48.33%).
- Hàng đợi cần kiểm tra (`unknown` / `ambiguous` / `body_only_heuristic`): **7,744** JD (xuất mẫu tại `role_error_samples.csv`).
- Trạng thái đánh giá trên nhãn độc lập: `pending_human_labels` (chưa có file nhãn tay; giữ nguyên `None` thay vì bịa chỉ số).

## 3. M05 — EDA & Tác động chuẩn hoá
- Trước chuẩn hoá (cột `skills` regex thô): 8,423 JD có kỹ năng (91 kỹ năng duy nhất).
- Sau chuẩn hoá (`skill_dictionary.v1.json`): 9,564 JD có kỹ năng (165 kỹ năng duy nhất).

### Các insight chính có bằng chứng JD
- **insight_overall_top_skills**: Trên toàn bộ corpus có trích xuất được kỹ năng (|J+|=9,564/14,999), 3 kỹ năng dẫn đầu là: SQL (27.01%, n=2583/9564), Python (25.67%, n=2455/9564), Git (23.62%, n=2259/9564). *(Caveat: Phản ánh các kỹ năng đã approved trong từ điển; một số kỹ năng trạng thái candidate chưa được tính.)*
- **insight_missingness_and_unknowns**: Tỷ lệ thiếu dữ liệu đáng kể: 7249/14999 JD (48.3%) chưa xác định primary_role (`unknown`), 11714/14999 JD (78.1%) không ghi rõ cấp độ (`seniority_norm`), và 5435/14999 JD không trích xuất được kỹ năng nào. *(Caveat: Không tự suy đoán giá trị thiếu; các phép tính coverage loại JD rỗng kỹ năng khỏi mẫu số |J+|.)*
- **insight_role_differentiation**: Nhu cầu kỹ năng phân hóa rõ theo từng nghề đủ mẫu: AI/ML Engineer (n+=300): Python (91.33%) & PyTorch (62.33%); Backend (n+=824): Docker (47.09%) & PostgreSQL (43.57%); Business Analyst (n+=302): Agile (44.7%) & Scrum (30.13%); Cloud (n+=55): Amazon Web Services (74.55%) & Microsoft Azure (60.0%). *(Caveat: Chỉ so sánh các nhóm nghề có |J+| >= 30; các nhóm ít mẫu hơn được gắn nhãn insufficient_data.)*

## 4. M07 & H2 — Role Profiles & Role Matching (Explore Mode)
- Trạng thái H2: `exploratory_pending_independent_labels` (số truy vấn đánh giá: **200**).
- Ghi chú khoa học: Chưa có bộ nhãn hồ sơ–role độc lập (profile_role_labels.csv). Kết quả dưới đây chỉ là kiểm thử thăm dò (exploratory) dùng 20% JD held-out làm proxy, không được dùng để khẳng định H2 đã được chứng minh.

| Phương pháp | NDCG@3 | NDCG@5 | Recall@3 | Recall@5 |
|---|---:|---:|---:|---:|
| Baseline (Simple Overlap) | 0.5092 | 0.5787 | 0.635 | 0.8 |
| Weighted Structural (TF-IDF + Cosine) | 0.589 | 0.6323 | 0.76 | 0.865 |
