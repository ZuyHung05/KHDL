# Báo cáo Person 2 — Role & Market Analyst (M03, M05, M07, H2)

## 1. Dữ liệu & Taxonomy mở
- Nguồn JD: `/Users/macbook/Documents/Code/KHDL/datasets/eligible_jds.csv` (tổng **14,999** JD eligible; đại diện **15,435** bản ghi gốc trước dedup).
- Taxonomy nghề: phiên bản `1.0.0` (17 nghề trong catalog; không khóa cứng 4 nghề).
- Từ điển kỹ năng: `dictionary` (phiên bản `0.2.0`).
- Số JD trích xuất được ≥ 1 kỹ năng (`|J+|`): **9,568/14,999** (thiếu kỹ năng: 36.21%).
- Ngưỡng đủ mẫu so sánh: `|J+| >= 30` → **16** nghề đủ mẫu, **1** nghề gắn nhãn `insufficient_data`.

## 2. M03 — Đánh giá phân loại nghề
- Số JD chưa rõ nghề (`unknown`): **7,249** (48.33%).
- Hàng đợi cần kiểm tra (`unknown` / `ambiguous` / `body_only_heuristic`): **7,744** JD (xuất mẫu tại `role_error_samples.csv`).
- Trạng thái đánh giá trên nhãn độc lập: `pending_human_labels` (chưa có file nhãn tay; giữ nguyên `None` thay vì bịa chỉ số).

## 3. M05 — EDA & Tác động chuẩn hoá
- Cột `skills` từ preparation: 9,568 JD có kỹ năng (165 kỹ năng duy nhất).
- Sau chuẩn hoá (`skill_dictionary.v1.json`): 9,568 JD có kỹ năng (165 kỹ năng duy nhất).

### Các insight chính có bằng chứng JD
- **insight_overall_top_skills**: Trên toàn bộ corpus có trích xuất được kỹ năng (|J+|=9,568/14,999), 3 kỹ năng dẫn đầu là: SQL (27.0%, n=2583/9568), Python (25.66%, n=2455/9568), Git (23.61%, n=2259/9568). *(Caveat: Kết quả trích xuất tự động từ các mục approved trong từ điển, chưa phải nhãn do người kiểm tra.)*
- **insight_missingness_and_unknowns**: Tỷ lệ thiếu dữ liệu đáng kể: 7249/14999 JD (48.3%) chưa xác định primary_role (`unknown`), 11714/14999 JD (78.1%) không ghi rõ cấp độ (`seniority_norm`), và 5431/14999 JD không trích xuất được kỹ năng nào. *(Caveat: Không tự suy đoán giá trị thiếu; các phép tính coverage loại JD rỗng kỹ năng khỏi mẫu số |J+|.)*
- **insight_role_differentiation**: Nhu cầu kỹ năng phân hóa rõ theo từng nghề đủ mẫu: AI/ML Engineer (n+=300): Python (91.33%) & PyTorch (62.33%); Backend (n+=824): Docker (47.09%) & PostgreSQL (43.57%); Business Analyst (n+=303): Agile (44.55%) & Scrum (30.03%); Cloud (n+=55): Amazon Web Services (74.55%) & Microsoft Azure (60.0%). *(Caveat: Chỉ so sánh các nhóm nghề có |J+| >= 30; các nhóm ít mẫu hơn được gắn nhãn insufficient_data.)*

## 4. M07 & H2 — Role Profiles & Role Matching (Explore Mode)
- Trạng thái H2: `exploratory_pending_independent_labels` (số truy vấn đánh giá: **200**).
- Ghi chú khoa học: Chưa có bộ nhãn hồ sơ–role độc lập (profile_role_labels.csv). Kết quả dưới đây chỉ là kiểm thử thăm dò (exploratory) dùng 20% JD held-out làm proxy, không được dùng để khẳng định H2 đã được chứng minh.

| Phương pháp | NDCG@3 | NDCG@5 | Recall@3 | Recall@5 |
|---|---:|---:|---:|---:|
| Baseline (Simple Overlap) | 0.5655 | 0.629 | 0.69 | 0.845 |
| Weighted Structural (TF-IDF + Cosine) | 0.6388 | 0.689 | 0.77 | 0.89 |
