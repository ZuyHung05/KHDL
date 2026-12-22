# Sổ tay vận hành

Tài liệu này gom các lệnh chạy chi tiết, trước đây nằm trong README: thu thập và chuẩn bị JD, cập nhật bộ dữ liệu chung, API, công cụ gán nhãn và lịch GitHub Actions. Phần giới thiệu dự án và kết quả nằm ở [README](../README.md).

## Cài đặt

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chrome
.venv/bin/python -m pytest -q
```

## Crawl và preparation

```bash
# Chạy một snapshot mới bằng Chrome ẩn (mỗi website được giới hạn trang/JD).
.venv/bin/python -m src.collection.monthly_crawl \
  --out-dir data/monthly_crawl/2026-12

# Chạy lại toàn bộ corpus: bản nhập lịch sử và một hay nhiều batch crawl mới.
.venv/bin/python -m src.pipeline prepare \
  --input data/inputs/legacy_import_20261127.parquet \
  --input data/monthly_crawl/2026-12/jobs.jsonl \
  --run-id all_2026_12 --execute

# Liệt kê các bản kết quả đã tạo.
.venv/bin/python -m src.pipeline status
```

Mỗi lần `prepare` tạo thư mục bất biến `data/curated/preparation/<run-id>/`, gồm ba CSV chia sẻ: `jds_all.csv`, `jds_eligible.csv`, `jds_eligible_labeled.csv`. Nếu thêm tháng tiếp theo, khai báo **toàn bộ** batch JSONL cần tính cùng bản nhập lịch sử. Không tự nối dữ liệu giữa các runner GitHub. Đầu vào local cũ đã được giữ ở `data/inputs/legacy_import_20261127.parquet`; đây là **văn bản đã biến đổi**, không phải HTML gốc. JSONL crawl lịch sử được lưu ở `data/raw/crawled_history/`.

Release tổng hợp hiện có cho nhóm: `data/curated/preparation/share_20261128/` (10.125 JD; 4.467 phù hợp; 3.279 phù hợp và đã có nghề chính). Xem `manifest.json` cùng thư mục khi trao đổi tệp để kiểm tra phiên bản và checksum.

## Dataset chia sẻ cho nhóm
[**datasets/eligible_jds.csv**](../datasets/eligible_jds.csv) là một tệp CSV UTF-8 có BOM, **14.999 JD duy nhất**: 4.467 JD từ release `share_20261128` (28/11/2026) và 10.532 JD IT nhập ngày 15/12/2026 từ hai bộ dữ liệu công khai (release `public_it_20261215`). Ngày 21/12/2026, cột `skills` và cờ `missing_skill_evidence` của toàn bộ kho được tính lại bằng từ điển `0.3.0` (`release_id` = `skills_v030_20261221` và `public_it_20261215_skills_v030`); nội dung JD không đổi. Mỗi dòng có `jd_id`, nguồn và URL gốc (nếu có), title, công ty, địa điểm, trạng thái Việt Nam/IT, nhóm nghề, nghề chính, mức chứng cứ gán nghề, kỹ năng và nội dung nhiệm vụ/yêu cầu/quyền lợi trong `jd_text`. Tất cả dòng đều có `eligibility_status=eligible`; **7.249 dòng có `primary_role=unknown`** nên chưa dùng làm nhãn nghề. Có 11.775 dòng `full_jd`, 1.757 `transformed_text` và 1.467 `partial_jd`; các trạng thái này đánh dấu chất lượng văn bản, không chứng minh HTML gốc đầy đủ.

Nguồn theo `source_id`: `tinix` 8.999, `it_job_posting` 2.076, `data_job_analysis` 1.757, `vietjobs` 1.533, `dpl_evaluation` 262, TopCV 262, ITviec 110. Email và số điện thoại trong nội dung được thay bằng nhãn giữ chỗ (`[email]`, `[số điện thoại]`) trước khi công bố — kể cả 194 email và 65 số điện thoại còn sót trong các dòng cũ, đã che ngày 15/12/2026. Đây là nhãn tự động phục vụ nghiên cứu, chưa phải ground truth; kiểm toán mẫu trước khi huấn luyện hoặc kết luận thị trường. Nội dung đến từ bên thứ ba; thành viên cần kiểm tra điều kiện sử dụng của từng nguồn trước khi tái phát hành ở nơi khác.

**Bộ dữ liệu công khai đã nhập** (tải tay vào `data/inputs/public/`, không commit):

| `source_id` | Nguồn | Giấy phép | Ghi chú |
|---|---|---|---|
| `tinix` | [tinixai/vietnamese-job-descriptions](https://huggingface.co/datasets/tinixai/vietnamese-job-descriptions) | CC BY-NC 4.0 — chỉ dùng phi thương mại, phải ghi nguồn | Lọc theo ngành IT; có năm đăng 2022–2026 và lương |
| `vietjobs` | [VinNLP/VietJobs](https://github.com/VinNLP/VietJobs) (LREC 2026), dữ liệu trên [Hugging Face](https://huggingface.co/datasets/dinhieufam/VietJobs) | MIT (theo repo GitHub) | Nhóm `công_nghệ_thông_tin_kỹ_thuật_số`; tin 07–10/2025; không dùng cột kỹ năng đã trích sẵn |

Hai nguồn này không có URL tin gốc. **Năm đăng và lương** nằm ở bảng phụ [datasets/enrichment/market_fields.csv](../datasets/enrichment/market_fields.csv) (khoá `jd_id`, chỉ có cho `tinix`/`vietjobs`) để không đổi schema CSV chung khi nhóm chưa thống nhất. Lương tính bằng triệu VND/tháng hoặc USD, không quy đổi tỷ giá; `salary_status` = `parsed` / `not_disclosed` / `unparsed` / `outlier` (> 200 triệu/tháng, giữ để kiểm toán, loại khỏi thống kê). Chạy lại:

```bash
python -m src.preparation.import_public_jd build --tinix data/inputs/public/tinix/data.parquet \
    --vietjobs data/inputs/public/vietjobs/VietJobs.csv --out data/inputs/public/public_it_<ngày>.parquet
python -m src.pipeline prepare --input data/inputs/public/public_it_<ngày>.parquet --run-id public_it_<ngày> --execute
python -m src.preparation.public_export --input data/curated/preparation/public_it_<ngày>/jds_eligible.csv --out <tạm>.csv
python -m src.preparation.merge_public_dataset --base datasets/eligible_jds.csv --incoming <tạm>.csv --out datasets/eligible_jds.csv
python -m src.preparation.import_public_jd finalize
```

Ví dụ đọc bằng Python:

```python
import pandas as pd
jobs = pd.read_csv('datasets/eligible_jds.csv', encoding='utf-8-sig')
known_roles = jobs[jobs['primary_role'] != 'unknown']
```

CSV này bắt đầu từ release `share_20261128`. Mỗi tháng, workflow chạy preparation cho batch mới, che thông tin liên hệ, gộp JD phù hợp vào tệp này theo URL/ID TopCV và commit nếu nội dung đổi. Khi URL trùng, bản có nội dung đầy đủ hơn được giữ lại. Vì GitHub runner không có toàn bộ đầu vào lịch sử, đây là **tập JD phù hợp tích lũy theo các lần chạy**, không phải bản chạy lại toàn corpus theo quy tắc mới. Tin cũ có thể đã hết hạn; kiểm tra `source_url` trước khi xem là vị trí đang tuyển. Nếu quy tắc preparation thay đổi, cần chạy lại toàn bộ input trên máy và thay thế bản công bố sau khi kiểm toán.

## Dashboard & API (Person 4)

Ngoài báo cáo tĩnh (`reports/skillgap/P4_DASHBOARD.html`, dùng artifact có sẵn), module
`src/skillgap/api.py` là một API nhẹ, chỉ đọc, bọc đúng các hàm phân tích offline
(`family_fit` / `gap` / `whatif`) — số liệu trả về luôn khớp báo cáo. Khi khởi chạy, nó
còn phục vụ luôn dashboard tương tác (FE) tại cùng origin, nên **FE + BE chỉ cần một
lệnh**:

```bash
# Nạp corpus 14.999 JD lần đầu (1–2 phút), rồi mở:
#   http://127.0.0.1:8000/   -> trang giới thiệu
#   http://127.0.0.1:8000/app -> dashboard tương tác (gõ kỹ năng của bạn)
#   http://127.0.0.1:8000/story -> câu chuyện dữ liệu: 7 phát hiện về corpus (nguồn lệch, phễu JD cho
#                                   người mới, trường còn thiếu, kỹ năng nền/đặc trưng, lợi ích biên theo giờ,
#                                   bẫy của chỉ số coverage, cặp kỹ năng) — kết luận sinh từ số liệu
#   http://127.0.0.1:8000/docs -> API docs, thử được từng endpoint
.venv/bin/uvicorn src.skillgap.api:app --reload --port 8000
```

Endpoints: `GET /api/health` (trạng thái + thống kê nguồn), `GET /api/meta` (nhóm nghề,
role, từ điển kỹ năng cho autocomplete), `POST /api/coverage` `{skills}` (multi-role fit),
`POST /api/gap` `{skills,target,target_kind}` (gap + minh chứng JD), `POST /api/whatif`
`{skills,add,target,target_kind}` (mô phỏng bổ sung kỹ năng), `GET /api/story` (số liệu trang câu chuyện dữ liệu), `POST /api/plan`
`{skills,target,target_kind,budget_hours,costs}` (chọn **tập** kỹ năng nên học trong ngân sách giờ — M09).

### Bộ nhãn tay cho H1 / M03 (gold set)

`datasets/labels/batch.json` giao **52 JD** (từ mẫu phân tầng theo nghề × nguồn) cho 1 người (`nguoi4`), nên chưa có
Cohen's kappa; muốn đo thì cần người thứ hai gán lại một phần. ~30% JD thuộc `dev` (được dùng khi chỉnh quy tắc), phần còn lại là `test`
(đóng băng, dùng để báo cáo). Gán nhãn **mù** tại `http://127.0.0.1:8000/label`: trang chỉ hiện tiêu đề và đúng
đoạn văn bản mà bộ trích xuất đọc, không hiện kỹ năng/nghề do hệ thống gán. Nhãn được ghi nối tiếp vào
`datasets/labels/gold_labels.jsonl` — commit file này để cả nhóm dùng chung.

```bash
python -m src.skillgap.labeling sample             # chỉ chạy lại khi muốn đổi batch (--force)
python -m src.skillgap.labeling evaluate           # H1 (keyword / alias / proposed, CI bootstrap),
                                                   # M03 macro F1, kappa -> reports/mining/h1_results.json
python -m src.mining.run --gold-roles datasets/labels/gold_roles.csv   # đưa nhãn nghề vào báo cáo M03 của Người 2
```

### Duyệt kỹ năng có gợi ý (H1)

Lần gán tự do đầu tiên (52 JD, một người) bỏ sót phần lớn kỹ năng nên không dùng để tính F1. Thay vào đó, trang
`/review` đưa sẵn ứng viên cho 36 JD `test`, người duyệt chọn Đúng / Sai / Không chắc. Ứng viên gộp từ ba bộ trích xuất
của H1, nhãn LLM và lần gán đầu; trang không cho biết ứng viên đến từ đâu. Khi báo cáo phải ghi rõ: một người duyệt,
và recall chỉ tính trong phạm vi danh sách ứng viên cùng các kỹ năng người duyệt thêm.

Kết quả hiện có (`review_decisions.jsonl`, 21/12/2026) vẫn còn ít nhất 10 lựa chọn sai rõ ràng nên **không dùng để
kết luận H1**; xem mục Độ chính xác trích xuất kỹ năng trong báo cáo.

```bash
python -m src.skillgap.review pool       # tạo datasets/labels/review_pool.json (đóng băng khi đã bắt đầu duyệt)
python -m src.skillgap.review evaluate   # -> reports/mining/h1_review_metrics.json
```

### Lập kế hoạch học theo ngân sách (M09 · H3)

`src/skillgap/optimizer.py` giải bài toán chọn tập kỹ năng làm coverage tăng nhiều nhất mà tổng giờ học
không vượt ngân sách. Vì coverage `C(S,J+)` cộng tính theo kỹ năng, đây là bài toán knapsack 0/1 và được giải
**chính xác** bằng quy hoạch động; hai baseline cùng ngân sách là chọn theo tần suất và greedy lợi ích/giờ. Mỗi
kế hoạch được kiểm chứng trên JD held-out (tách theo `duplicate_cluster_id`). Số giờ mỗi kỹ năng lấy từ
[`configs/skills/learning_hours.v2.json`](../configs/skills/learning_hours.v2.json): trung vị thời lượng công bố của
460 khóa học Coursera, từng khóa có tên và địa chỉ trong `learning_hours_courses.v2.csv`. Tạo lại bằng
`python scripts/build_learning_hours.py`. Đó là độ dài khóa nhập môn, không phải thời gian để thành thạo, và **chờ nhóm
duyệt**. Bảng ước lượng cũ (`learning_cost_assumptions.v1.json`) chỉ giữ để so sánh; dùng lại bằng `SKILLGAP_COSTS`. Người dùng ghi đè được từng kỹ năng. Kỹ năng không có ước lượng không bao giờ được coi là 0 giờ.
Chưa có quan hệ tiên quyết được kiểm chứng nên kết quả là một tập, không phải thứ tự học.

```bash
# Thực nghiệm H3 (~30s): ghi reports/evaluation/{h3_results.json,H3_REPORT.md,h3_budget_curve.png}
make h3
```

Cấu hình qua biến môi trường: `SKILLGAP_DATASET`, `SKILLGAP_DICTIONARY`,
`SKILLGAP_TAXONOMY`, `SKILLGAP_MIN_JDS`, `SKILLGAP_COSTS`. API không ghi dữ liệu, không cần đăng nhập;
để public chỉ an toàn cho demo — khoá CORS/auth nếu đưa ra khỏi máy local.

## Nhãn tham chiếu do LLM tạo cho H1

Dùng để đo trích xuất kỹ năng khi chưa có nhãn người. Đây là nhãn tham chiếu do LLM tạo,
không phải ground truth: F1 tính ra là độ khớp với tham chiếu LLM.

Kết quả trong báo cáo (`reports/mining/h1_llm_metrics.json`) đo trên từ điển 0.2.0. **Đừng chạy lại `evaluate-llm` trên 0.3.0 rồi ghi đè**:
luật của 0.3.0 được viết sau khi đã xem lỗi của chính các JD này, và nhãn chỉ có 169 kỹ năng cũ.

1. `cp .env.example .env.local` rồi điền `SKILLGAP_LLM_API_KEY` (file đã bị git bỏ qua).
   Script chỉ đọc biến này và luôn gửi tới `SKILLGAP_LLM_BASE_URL`; không dùng biến `ANTHROPIC_*`.
2. `python -m src.skillgap.llm_annotator --limit 3` để thử, rồi chạy lại không có `--limit`
   (120 JD × 2 lượt). Chạy lại cùng lệnh sẽ chỉ gọi các JD còn thiếu hoặc lỗi.
3. `python -m src.skillgap.llm_reference` → `datasets/labels/llm_gold_reference.jsonl` + manifest.
4. `python -m src.skillgap.labeling evaluate-llm` → `reports/mining/h1_llm_metrics.json`,
   `h1_llm_table.csv`, `h1_llm_errors.csv`, `h1_llm_f1.png`.

## Lịch GitHub Actions

Workflow [monthly-job-crawl.yml](../.github/workflows/monthly-job-crawl.yml) chạy **09:17 ngày 1 hằng tháng giờ Việt Nam**, hoặc chạy thủ công bằng `workflow_dispatch`. Nó dùng một phiên Chrome ẩn, dừng nguồn khi gặp Cloudflare, chạy cùng pipeline preparation trên snapshot tháng và lưu `summary.json`. Nếu có JD phù hợp mới, workflow cập nhật `datasets/eligible_jds.csv` và push bằng `GITHUB_TOKEN` (cần quyền ghi nhánh trong cấu hình repository). Artifact JD đầy đủ của tháng chỉ được tải lên khi repository private; GitHub artifact hết hạn tối đa sau 90 ngày. Lịch chỉ hoạt động khi workflow nằm trên default branch. Nếu toàn bộ nguồn bị chặn hoặc không tải được JD, run báo lỗi và không cập nhật CSV.

Trước khi gộp, workflow chạy `src.preparation.drift_check` để so đợt crawl với mốc trong `configs/drift_baseline.json`. Mỗi nguồn được so với mốc của chính nguồn đó trên bốn chỉ số máy tự tính được, không cần nhãn người: tỉ lệ tin không có kỹ năng, số kỹ năng trung bình mỗi tin, tỉ lệ tin không rõ nghề, tỉ lệ tin có văn bản quá ngắn, cùng độ lệch phân bố kỹ năng phổ biến. Lệch quá sai số lấy mẫu thì chỉ cảnh báo trong phần tóm tắt của run. Dấu hiệu bộ tách hoặc bộ trích hỏng (từ 60% tin không có kỹ năng, từ 50% tin quá ngắn, hoặc số kỹ năng mỗi tin giảm còn dưới 40% mốc) thì run dừng và không cập nhật CSV. Báo cáo nằm trong artifact `drift_report.json`. Khi cố ý đổi từ điển hoặc dữ liệu, tạo lại mốc:

```bash
.venv/bin/python -m src.preparation.drift_check --build-baseline \
  --input datasets/eligible_jds.csv --baseline configs/drift_baseline.json
```

Chưa bật LLM tự động. Code phân loại Gemini cũ và checkpoint gắn với pipeline đã bỏ không còn trong luồng hiện hành. Muốn gán nhãn `unknown` bằng LLM về sau cần kho lưu riêng, khóa API, hạn mức token và kiểm toán nhãn.
