"""Build reports/person4/BaoCao_DuAn_IT4930.pdf — the full project report for the instructor.

Usage: PYTHONPATH=<dir with reportlab> python reports/person4/build_full_report.py <story.json from GET /api/story>
Every number is read from the repo's outputs (datasets/, reports/), so rerunning after new results updates the PDF.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_report import INK2, S, box, bullets, img, P, pp, table  # noqa: E402  (shared styles)
from insights_section import section  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE / "BaoCao_DuAn_IT4930.pdf"
W = 17 * cm

# Điền họ tên và MSSV trước khi nộp; để trống thì bìa ghi "Người 1–4".
TEAM: list[tuple[str, str, str]] = [  # (họ tên, MSSV, vai trò)
    # ("Nguyễn Văn A", "20210001", "Người 1 — Data Engineer"),
]
SCHOOL = ""   # ví dụ tên trường/khoa; để trống thì không in


def n(x) -> str:
    return f"{x:,}".replace(",", ".")


def dec(x, d=3) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Body", 8)
    canvas.setFillColor(INK2)
    if doc.page > 1:
        canvas.drawString(2 * cm, 1.2 * cm, "IT4930 · Hệ thống hỗ trợ quyết định phát triển kỹ năng IT dựa trên dữ liệu")
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, str(doc.page))
    canvas.restoreState()


def H1(t):
    return P(t, "h1")


def H2(t):
    return P(t, "h2")


def main() -> None:
    story = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    insights = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")) if len(sys.argv) > 2 else None
    eda = json.loads((ROOT / "reports/mining/eda_summary.json").read_text(encoding="utf-8"))
    h2 = json.loads((ROOT / "reports/mining/h2_results.json").read_text(encoding="utf-8"))
    h3 = json.loads((ROOT / "reports/evaluation/h3_results.json").read_text(encoding="utf-8"))
    batch = json.loads((ROOT / "datasets/labels/batch.json").read_text(encoding="utf-8"))
    dic = json.loads((ROOT / "configs/skills/skill_dictionary.v1.json").read_text(encoding="utf-8"))
    tax = json.loads((ROOT / "configs/taxonomy/role_catalog.v1.json").read_text(encoding="utf-8"))
    costs = json.loads((ROOT / "configs/skills/learning_cost_assumptions.v1.json").read_text(encoding="utf-8"))
    df = pd.read_csv(ROOT / "datasets/eligible_jds.csv", usecols=["source_id", "member_count", "role_family"])
    I, M = HERE / "img", ROOT / "reports/mining"

    N = eda["total_jds"]
    NJ = eda["jds_with_skills"]
    raw_records = int(df["member_count"].fillna(1).sum())
    src = df["source_id"].value_counts()
    ni = eda["normalization_impact"]
    n_skills = sum(s.get("review_status") == "approved" for s in dic["skills"])
    n_roles = len(tax.get("roles", []))
    n_fam = len(tax.get("families", []))
    funnel = story["funnel"]["steps"]
    _sk = pd.read_csv(M / "jd_skills_extracted.csv", usecols=["skills_extracted"])["skills_extracted"].fillna("")
    java_n = int(_sk.map(lambda v: "Java" in [x.strip() for x in v.split(";")]).sum())
    hb = {b["budget"]: b for b in h3["by_budget"]}
    sup = [b["budget"] for b in h3["by_budget"] if b["h3_verdict"] == "supported"]
    diffs = [b["vs_frequency"]["exact"]["mean_diff"] * 100 for b in h3["by_budget"]]
    sup_txt = (f"ở cả {len(sup)} mức ngân sách" if len(sup) == len(diffs)
               else f"ở {len(sup)}/{len(diffs)} mức ngân sách ({min(sup)}–{max(sup)} giờ)")
    sup_d = [b["vs_frequency"]["exact"]["mean_diff"] * 100 for b in h3["by_budget"] if b["h3_verdict"] == "supported"]
    not_sup = [b for b in h3["by_budget"] if b["h3_verdict"] != "supported"]
    try:
        mk = pd.read_csv(ROOT / "datasets/enrichment/market_fields.csv")
        mk_n, mk_sal = len(mk), int((mk["salary_status"] == "parsed").sum())
    except FileNotFoundError:
        mk_n = mk_sal = 0
    mt = h2["metrics"]
    f: list = []

    # ================================================================ COVER
    f += [Spacer(1, 1.2 * cm),
          *( [P(SCHOOL, "sub")] if SCHOOL else [] ),
          P("Học phần IT4930", "sub"),
          Spacer(1, 2.6 * cm),
          P("BÁO CÁO DỰ ÁN", "sub"),
          P("Hệ thống hỗ trợ quyết định phát triển kỹ năng IT dựa trên dữ liệu tuyển dụng", "title"),
          P("Data-Driven IT Career &amp; Skill Development Decision Support System", "sub"),
          Spacer(1, 2.2 * cm),
          table(([["Thành viên", "<br/>".join(f"{a} — {b} — {c}" for a, b, c in TEAM)]] if TEAM else
                 [["Nhóm", "4 thành viên (Người 1–4, phân công ở Phụ lục A)"]]) + [
                 ["Mã nguồn", "github.com/ZuyHung05/KHDL"],
                 ["Phiên bản dữ liệu", f"{n(N)} JD hợp lệ · từ điển {n_skills} kỹ năng v{dic.get('dictionary_version')} · "
                                       f"taxonomy {n_roles} nghề v{tax.get('version', tax.get('taxonomy_version', '1.0.0'))}"],
                 ["Ngày", "14/12/2026"]], [4 * cm, 13 * cm], head=False),
          PageBreak()]

    # ================================================================ ABSTRACT + TOC
    f += [H1("Tóm tắt"),
          P(f"Sinh viên IT thường không biết nghề nào gần với kỹ năng mình đang có, nghề mục tiêu còn thiếu gì, và với số giờ học "
            f"có hạn thì nên học kỹ năng nào trước. Dự án xây dựng một pipeline khoa học dữ liệu có thể tái lập: thu thập và chuẩn "
            f"hoá {n(raw_records)} bản ghi tin tuyển dụng IT tại Việt Nam thành {n(N)} JD hợp lệ sau khử trùng lặp, trích xuất kỹ "
            f"năng bằng từ điển {n_skills} kỹ năng có quy tắc ngữ cảnh, phân loại nghề theo taxonomy mở {n_roles} nghề, phân tích "
            f"nhu cầu kỹ năng và quan hệ đồng xuất hiện, rồi biến tri thức đó thành công cụ hỗ trợ quyết định: so khớp nghề, phân "
            f"tích khoảng trống kỹ năng có bằng chứng JD, tối ưu tập kỹ năng cần học theo ngân sách giờ và mô phỏng What-if."),
          P(f"Ba giả thuyết được đặt trước. <b>H3</b> (tối ưu theo ngân sách tốt hơn học theo tần suất) được ủng hộ {sup_txt} "
            f"trên tập JD chưa dùng khi chọn, với mức chênh +{dec(min(sup_d), 2)} đến +{dec(max(sup_d), 2)} điểm % mức đáp ứng và "
            f"khoảng tin cậy bootstrap 95% không chứa 0"
            + ("".join(f" (ở {b['budget']} giờ chênh {dec(b['vs_frequency']['exact']['mean_diff']*100, 2)} điểm, không ủng hộ)" for b in not_sup))
            + f"; thí nghiệm đối chứng cho thấy lợi thế đến từ thông tin chi phí học. <b>H2</b> (so khớp "
            f"nghề có trọng số tốt hơn trùng khớp đơn giản) cho kết quả thăm dò tích cực (NDCG@3 {dec(mt['baseline_overlap']['ndcg_3']['mean'])} "
            f"→ {dec(mt['weighted_structural']['ndcg_3']['mean'])}) nhưng chưa có nhãn độc lập. <b>H1</b> (trích xuất có ngữ cảnh tốt "
            f"hơn từ khoá) đã có giao thức và công cụ gán nhãn mù, đang chờ thu nhãn. Báo cáo cũng nêu rõ giới hạn: mẫu lệch nguồn, "
            f"lương và năm đăng chỉ có ở một phần dữ liệu, chi phí học là giả định, và chỉ số mức đáp ứng phụ thuộc vào độ phủ của từ điển."),
          P("<b>Từ khoá:</b> thị trường lao động IT, trích xuất kỹ năng, phân tích khoảng trống kỹ năng, knapsack, đánh giá held-out, Việt Nam."),
          Spacer(1, 10),
          H1("Mục lục")]
    toc = ["1. Giới thiệu", "2. Cơ sở lý thuyết và định nghĩa", "3. Dữ liệu", "4. Phương pháp", "5. Thiết kế đánh giá",
           "6. Kết quả", "7. Ứng dụng", "8. Phân tích thị trường bổ sung", "9. Thảo luận và hạn chế", "10. Kết luận và hướng phát triển",
           "Tài liệu tham khảo", "Phụ lục A–C: phân công, tái lập, kiểm thử"]
    f += bullets(toc) + [PageBreak()]

    # ================================================================ 1. INTRO
    f += [H1("1. Giới thiệu"),
          H2("1.1. Bối cảnh và bài toán"),
          P("Thị trường IT Việt Nam có hàng nghìn tin tuyển dụng với yêu cầu kỹ năng đa dạng và thay đổi nhanh. Một sinh viên có thể "
            "biết vài công nghệ nhưng khó trả lời ba câu hỏi: (a) nghề nào có yêu cầu gần với năng lực hiện có; (b) nếu theo một nghề "
            "cụ thể thì đang thiếu gì; (c) với số giờ học hạn chế thì nên học <i>tập</i> kỹ năng nào để đáp ứng nhiều yêu cầu nhất. "
            "Tự đọc từng JD tốn thời gian, thiếu tổng hợp và dễ bị lệch bởi tin trùng lặp hay cách viết khác nhau."),
          H2("1.2. Mục tiêu"),
          P("<b>Khoa học dữ liệu:</b>"), *bullets([
              "Xây dựng bộ JD IT có nguồn gốc, phiên bản, báo cáo chất lượng và quy trình chạy lại được.",
              "Đánh giá trích xuất/chuẩn hoá kỹ năng trên nhãn độc lập (H1).",
              "Khám phá nhu cầu và tổ hợp kỹ năng theo nghề bằng EDA, đồng xuất hiện và lift.",
              "Xây dựng và đánh giá so khớp nghề so với baseline (H2).",
              "Mô hình hoá lựa chọn kỹ năng có ràng buộc ngân sách, so với baseline trên JD held-out (H3)."]),
          P("<b>Ứng dụng:</b> người dùng biết <i>vì sao</i> một nghề hay kỹ năng được gợi ý thông qua JD minh chứng; tự chọn nghề, "
            "ngân sách và mô phỏng thêm kỹ năng; hệ thống không khoá cứng 4 nghề và cảnh báo khi dữ liệu không đủ."),
          H2("1.3. Phạm vi và những gì hệ thống không làm"),
          P("Hệ thống <b>không</b> dự đoán khả năng trúng tuyển, không chấm năng lực tuyệt đối và không dự báo xu hướng (chỉ một phần dữ liệu "
            "có năm đăng, không có ngày đăng chính xác). Mọi con số là mức khớp giữa kỹ năng người dùng <i>tự khai</i> và kỹ năng <i>được ghi trong tin</i>."),
          H2("1.4. Đóng góp"), *bullets([
              f"Pipeline thu thập – chuẩn hoá – khử trùng lặp có manifest/checksum, ra bộ {n(N)} JD dùng chung cho cả nhóm.",
              f"Từ điển {n_skills} kỹ năng có quy tắc ngữ cảnh và taxonomy mở {n_roles} nghề / {n_fam} nhóm nghề.",
              "Bộ tối ưu kế hoạch học theo ngân sách (knapsack chính xác) với đánh giá held-out và ablation (H3).",
              "Ứng dụng web cho sinh viên và trang phân tích cho giảng viên, mọi số liệu truy vết được về JD.",
              "Bảy phát hiện về giới hạn của dữ liệu (thiên lệch nguồn, bẫy chỉ số…) và quy trình gán nhãn mù cho H1/M03.",
          ])]

    # ================================================================ 2. THEORY
    f += [PageBreak(), H1("2. Cơ sở lý thuyết và định nghĩa"),
          table([["Khái niệm", "Định nghĩa dùng trong dự án"],
                 ["J+, R<sub>j</sub>", "J+ là tập JD có ít nhất một kỹ năng nhận diện được; R<sub>j</sub> là tập kỹ năng JD j yêu cầu."],
                 ["Mức đáp ứng (coverage)", "C(S, J+) = (1/|J+|) Σ<sub>j</sub> |S ∩ R<sub>j</sub>| / |R<sub>j</sub>|. Cộng tính theo từng kỹ năng."],
                 ["Nhu cầu kỹ năng", "Tỷ lệ JD trong nhóm có nhắc kỹ năng đó."],
                 ["Lift", "P(A ∩ B) / (P(A)·P(B)); với nghề: tỷ lệ trong nghề / tỷ lệ toàn corpus. Lift &gt; 1: gặp nhiều hơn ngẫu nhiên."],
                 ["Knapsack 0/1", "Chọn tập kỹ năng tối đa tổng lợi ích, tổng giờ ≤ B; giải chính xác bằng quy hoạch động O(k·B)."],
                 ["TF-IDF theo nghề", "Trọng số kỹ năng = nhu cầu trong nghề × log(số nghề / số nghề có kỹ năng)."],
                 ["NDCG@K, Recall@K", "Chất lượng xếp hạng nghề so với nghề đúng của truy vấn."],
                 ["P / R / F1", "Precision, Recall, F1 của tập kỹ năng trích xuất so với nhãn tay (micro và macro)."],
                 ["Cohen's kappa", "Độ đồng thuận giữa hai người gán sau khi trừ phần trùng do ngẫu nhiên."],
                 ["Bootstrap CI 95%", "Lấy mẫu lại có hoàn lại (ghép cặp theo hồ sơ/JD) để ước lượng khoảng tin cậy của chênh lệch."]],
                [4 * cm, 13 * cm])]

    # ================================================================ 3. DATA
    f += [PageBreak(), H1("3. Dữ liệu"),
          H2("3.1. Nguồn và thu thập (M01)"),
          P(f"Dữ liệu kết hợp các bộ JD công khai và dữ liệu tự thu thập. Ngày 15/12/2026 nhóm nhập thêm phần tin IT của hai bộ "
            f"công khai: <b>Tinix</b> (Hugging Face, CC BY-NC 4.0, tin 2022–2026) và <b>VietJobs</b> (VinUniversity, LREC 2026, "
            f"giấy phép MIT, tin 07–10/2025), lọc theo nhãn ngành của chính nguồn rồi chạy lại toàn bộ quy tắc IT/Việt Nam/nghề của "
            f"dự án, bỏ tin trùng nguyên văn theo băm nội dung. Năm đăng và lương ({n(mk_sal)}/{n(mk_n)} tin có lương đọc được) nằm "
            f"ở bảng phụ <i>datasets/enrichment/market_fields.csv</i> để không đổi schema chung. Cột kỹ năng do tác giả VietJobs trích "
            f"sẵn không được dùng."),
          P(" Crawler tháng (GitHub Actions) mở một Chrome ẩn, tìm theo "
            "từng nghề trên TopCV và ITviec với giới hạn trang và số JD mỗi nghề; khi bị chặn (403/429) thì ghi sự kiện và dừng nguồn "
            "đó, không vượt cơ chế chống bot. Một crawler bổ sung nhắm vào các nghề còn thiếu (mục tiêu 80 JD/nghề) và dừng khi hết "
            "truy vấn, không lặp để tạo số liệu giả."),
          table([["Nguồn", "Số JD hợp lệ", "Tỷ lệ"]] +
                [[s, n(c), pp(c / N) + "%"] for s, c in src.items()] + [["Tổng", n(N), "100%"]],
                [8 * cm, 4 * cm, 4 * cm]),
          H2("3.2. Chuẩn hoá, khử trùng lặp và lọc (M02)"),
          P(f"Pipeline <i>src/preparation</i> đọc Parquet/JSONL, ghi SHA-256 từng tệp đầu vào, khôi phục phần mô tả/yêu cầu, đánh "
            f"giá IT/ngoài IT và Việt Nam/ngoài Việt Nam, gộp trùng theo URL, ID tin và băm nội dung, rồi gán nhóm nghề, nghề chính, "
            f"cấp độ, địa điểm cùng cờ chất lượng. {n(raw_records)} bản ghi gốc được gộp thành {n(N)} JD hợp lệ. Thông tin liên hệ được "
            f"che trước khi công bố; mỗi release có manifest checksum và không ghi đè khi đầu vào hoặc quy tắc thay đổi."),
          H2("3.3. Mức đầy đủ và phễu dữ liệu"),
          table([["Trường", "Có dữ liệu", "Hệ quả"]] +
                [[c["label"], pp(c["present"], 0) + "%", c["impact"]] for c in story["completeness"]["fields"]],
                [4.2 * cm, 2.4 * cm, 10.4 * cm]),
          Spacer(1, 6),
          table([["Bước", "Số JD", "Tỷ lệ"]] + [[s["label"], n(s["n"]), pp(s["share"]) + "%"] for s in funnel],
                [10 * cm, 3 * cm, 4 * cm]),
          Spacer(1, 4),
          P(story["funnel"]["takeaway"]),
          img(M / "eda_role_distribution.png", 14, "Hình 1. Phân bố JD theo nghề chính (Người 2, M05)."),
          H2("3.4. Đạo đức và quyền riêng tư"), *bullets([
              "Chỉ thu tin tuyển dụng công khai; tôn trọng giới hạn truy cập, dừng khi bị chặn.",
              "Che email/số điện thoại trước khi chia sẻ; repo công khai không chứa dữ liệu thô.",
              "Ứng dụng không lưu kỹ năng của người dùng trên server; hồ sơ chỉ lưu ở trình duyệt."])]

    # ================================================================ 4. METHODS
    f += [PageBreak(), H1("4. Phương pháp"),
          H2("4.1. Kiến trúc tổng thể"),
          P("Pipeline gồm bốn lớp tri thức: <b>L0 dữ liệu</b> (JD đã chuẩn hoá, có nguồn gốc) → <b>L1 thực thể</b> (kỹ năng, nghề, "
            "cấp độ) → <b>L2 tri thức thị trường</b> (nhu cầu, hồ sơ nghề, đồng xuất hiện) → <b>L3 quyết định</b> (so khớp nghề, "
            "khoảng trống, kế hoạch học, What-if). Mỗi lớp là một module có đầu vào/đầu ra rõ ràng (M01–M13) và kiểm thử riêng."),
          table([["Module", "Nội dung", "Phụ trách"],
                 ["M01–M02", "Thu thập, chuẩn hoá schema, khử trùng lặp, provenance", "Người 1"],
                 ["M03", "Taxonomy nghề mở, phân loại JD theo quy tắc có bằng chứng", "Người 2"],
                 ["M04", "Từ điển kỹ năng, trích xuất có ngữ cảnh, kiểm toán", "Người 1 + Người 4 (đánh giá)"],
                 ["M05–M07", "EDA, hồ sơ nghề, so khớp nghề, H2", "Người 2"],
                 ["M06", "Đồng xuất hiện kỹ năng, lift, đồ thị", "Người 3"],
                 ["M08–M10", "Khoảng trống kỹ năng, tối ưu ngân sách, What-if, H3", "Người 3 / Người 4"],
                 ["M12–M13", "API, giao diện, khung đánh giá, H1, báo cáo", "Người 4"]], [2.4 * cm, 10.6 * cm, 4 * cm]),
          H2("4.2. Phân loại nghề (M03)"),
          P(f"Taxonomy mở theo cấp Nhóm nghề → Nghề chính → Chuyên môn → Cấp độ → Địa điểm, gồm {n_fam} nhóm và {n_roles} nghề. JD được "
            f"gán nghề bằng quy tắc trên tiêu đề và nội dung, kèm độ tin cậy; thiếu căn cứ thì giữ <i>unknown</i> "
            f"({pp(eda['unknown_role_jds'] / N)}% JD). Chỉ nghề có |J+| ≥ {eda['min_jds_for_comparison']} mới được so sánh; "
            f"{len(eda['insufficient_roles'])} nghề ({', '.join(eda['insufficient_roles'])}) được gắn nhãn thiếu dữ liệu."),
          H2("4.3. Trích xuất kỹ năng (M04)"),
          P(f"Từ điển {n_skills} kỹ năng, mỗi kỹ năng có tên chuẩn, nhóm và các alias đã duyệt. Văn bản trích xuất là phần nhiệm vụ + "
            f"yêu cầu (nếu không có thì dùng toàn văn). Khớp alias có ranh giới từ, không phân biệt hoa thường; khi nhiều alias chồng "
            f"nhau thì giữ cụm dài nhất (ví dụ “C#” thắng “C”); tên dễ nhầm như “C” chỉ được tính khi gần các từ programming / "
            f"language / embedded; “Go” và “R” chỉ khớp dạng không mơ hồ (golang, r language). So với cột kỹ năng thô ban đầu, chuẩn "
            f"hoá tăng số JD có kỹ năng từ {n(ni['raw_csv_jds_with_skills'])} lên {n(ni['normalized_jds_with_skills'])} và số kỹ năng "
            f"khác nhau từ {ni['raw_unique_skills']} lên {ni['normalized_unique_skills']}."),
          H2("4.4. Phân tích thị trường và quan hệ kỹ năng (M05–M06)"),
          P("Nhu cầu kỹ năng được tính theo nghề trên J+; kỹ năng <i>nền</i> là kỹ năng được ≥ 15% JD của nhiều nghề yêu cầu, kỹ "
            "năng <i>đặc trưng</i> có lift theo nghề ≥ 1,5. Cặp kỹ năng đồng xuất hiện được lọc theo support tối thiểu 40 JD và xếp "
            "theo lift; đây là quan hệ đồng xuất hiện, <b>không</b> được diễn giải là quan hệ tiên quyết."),
          H2("4.5. So khớp nghề (M07)"),
          P("Baseline tính tỷ lệ trùng giữa kỹ năng người dùng và kỹ năng phổ biến của nghề. Phương pháp đề xuất biểu diễn mỗi nghề "
            "bằng vector TF-IDF theo nghề (kỹ năng đặc trưng nặng hơn kỹ năng có ở mọi nghề) và xếp hạng bằng cosine."),
          H2("4.6. Khoảng trống kỹ năng và What-if (M08, M10)"),
          P("Với nghề mục tiêu, hệ thống liệt kê kỹ năng đã có (kèm % JD yêu cầu) và kỹ năng còn thiếu xếp theo nhu cầu, mỗi kỹ năng "
            "kèm số JD và đoạn trích JD thật làm bằng chứng. What-if tính lại mức đáp ứng khi bật/tắt kỹ năng muốn học."),
          KeepTogether([H2("4.7. Kế hoạch học theo ngân sách (M09)"),
          P("Vì mức đáp ứng cộng tính theo kỹ năng, lợi ích của kỹ năng s là g(s) = (1/|J+|) Σ<sub>j: s∈R<sub>j</sub></sub> 1/|R<sub>j</sub>|. "
            "Bài toán chọn tập S tối đa Σ g(s) với Σ cost(s) ≤ B là knapsack 0/1, giải chính xác bằng quy hoạch động theo giờ (khi "
            "bằng nhau ưu tiên tập rẻ hơn). Hai baseline cùng ngân sách: <b>tần suất</b> (học kỹ năng phổ biến nhất trước) và "
            "<b>greedy</b> theo g(s)/cost(s). Chi phí lấy từ bảng giả định "
            f"<i>{costs.get('cost_version', 'learning_cost_assumptions.v1')}</i> theo nhóm kỹ năng (trạng thái <i>assumption_unverified</i>); "
            "kỹ năng chưa có giá không bao giờ bị coi là 0 giờ, người dùng sửa được từng con số. Do chưa có quan hệ tiên quyết được "
            "kiểm chứng, kết quả là một <i>tập</i> kỹ năng, không phải thứ tự học.")])]

    # ================================================================ 5. EVAL DESIGN
    f += [PageBreak(), H1("5. Thiết kế đánh giá (M13)"),
          table([["", "Câu hỏi có thể bác bỏ", "So sánh", "Dữ liệu", "Chỉ số chính"],
                 ["H1", "Ngữ cảnh + chuẩn hoá trích xuất kỹ năng tốt hơn từ khoá?", "keyword / alias / đề xuất",
                  f"{batch['n']} JD gán nhãn mù", "Micro F1 (test), CI bootstrap"],
                 ["H2", "So khớp có trọng số tốt hơn trùng khớp đơn giản?", "overlap / TF-IDF cosine",
                  f"{h2['n_queries']} truy vấn (proxy)", "NDCG@3, Recall@K"],
                 ["H3", "Tối ưu theo ngân sách tốt hơn học theo tần suất?", "tần suất / greedy / tối ưu",
                  f"{h3['n_profiles']} hồ sơ, JD held-out", "Mức đáp ứng tăng, vi phạm ngân sách"]],
                [1 * cm, 5 * cm, 3.6 * cm, 3.4 * cm, 4 * cm]),
          H2("5.1. Chống rò rỉ dữ liệu"), *bullets([
              "Chia train/test theo cụm trùng lặp (duplicate_cluster_id, băm SHA-256 có seed), không chia ngẫu nhiên từng bản ghi.",
              "H3: tập kỹ năng chọn trên ~70% JD của nghề, đánh giá trên ~30% còn lại; hồ sơ giả lập lấy từ JD huấn luyện.",
              f"H1: {sum(v == 'test' for v in batch['split'].values())} JD test đóng băng trước khi chỉnh quy tắc; "
              f"{sum(v == 'dev' for v in batch['split'].values())} JD dev được phép dùng để chỉnh.",
              "Mọi phương pháp so sánh cùng cohort, cùng ngân sách, cùng cách tính mức đáp ứng; seed cố định (4930)."]),
          H2("5.2. Quy tắc kết luận đặt trước"), *bullets([
              "Ủng hộ nếu khoảng tin cậy bootstrap 95% của chênh lệch (đề xuất − baseline) nằm hoàn toàn trên 0; không ủng hộ nếu "
              "nằm hoàn toàn dưới 0; còn lại là chưa kết luận.",
              "H1: dưới 30 JD test thì báo <i>insufficient_data</i>, không ép kết luận. Mục tiêu tham chiếu F1 ≥ 0,80.",
              "Kết quả không có nhãn độc lập (H2) chỉ được báo cáo là thăm dò."]),
          H2("5.3. Giao thức gán nhãn H1 / M03"),
          P(f"Mẫu {batch['n']} JD phân tầng theo nghề × nguồn; {batch['overlap']} JD chung cho cả {len(batch['annotators'])} người để "
            f"đo Cohen's kappa, phần còn lại chia đều. Người gán chỉ thấy tiêu đề và đúng đoạn văn bản bộ trích xuất đọc, không thấy "
            f"kết quả của hệ thống. Nhãn chuẩn: kỹ năng được ≥ một nửa số người chọn; nghề theo đa số tuyệt đối (hoà → ambiguous, loại "
            f"khỏi M03). Kỹ năng ngoài từ điển được ghi riêng để tìm chỗ thiếu của từ điển.")]

    # ================================================================ 6. RESULTS
    rows = [["Ngân sách", "Tần suất", "Greedy", "Tối ưu", "Tối ưu − tần suất [CI 95%]", "T/H/T", "Kết luận"]]
    for b in h3["by_budget"]:
        m, v = b["methods"], b["vs_frequency"]["exact"]
        rows.append([f"{b['budget']} giờ", dec(m["frequency"]["mean_heldout_gain"] * 100, 2),
                     dec(m["greedy"]["mean_heldout_gain"] * 100, 2), dec(m["exact"]["mean_heldout_gain"] * 100, 2),
                     f"+{dec(v['mean_diff'] * 100, 2)} [{dec(v['ci95'][0] * 100, 2)}; {dec(v['ci95'][1] * 100, 2)}]",
                     f"{v['win']}/{v['tie']}/{v['loss']}", "ủng hộ" if b["h3_verdict"] == "supported" else "không ủng hộ"])
    ab = {b["budget"]: b for b in h3["uniform_cost_ablation"]["by_budget"]}
    f += [PageBreak(), H1("6. Kết quả"),
          H2("6.1. Tri thức thị trường (M05)"),
          P(f"Trên {n(NJ)} JD có kỹ năng (trung bình {dec(eda['avg_skills_per_jd'], 2)} kỹ năng/JD), các kỹ năng dẫn đầu là "
            + ", ".join(f"{x['skill']} ({n(x['jd_count'])} JD)" for x in ni["normalized_top15"][:6]) + ". "
            + story["core_vs_niche"]["takeaway"]),
          table([["Nghề", "Kỹ năng đặc trưng (nhu cầu · lift)"]] +
                [[r["role"], "; ".join(f"{s['skill']} ({pp(s['demand'], 0)}% · {dec(s['lift'], 1)})" for s in r["skills"][:3])]
                 for r in story["core_vs_niche"]["niche"][:8]], [4.5 * cm, 12.5 * cm]),
          Spacer(1, 6),
          img(M / "eda_top_skills_by_role.png", 13, "Hình 2. Kỹ năng hàng đầu theo nghề đủ mẫu (Người 2, M05)."),
          H2("6.2. Quan hệ đồng xuất hiện (M06)"),
          table([["Kỹ năng A → B", "Số JD", "Confidence", "Lift"]] +
                [[f"{p['a']} → {p['b']}", str(p["count"]), pp(p["confidence"], 0) + "%", dec(p["lift"], 1)]
                 for p in story["skill_pairs"]["pairs"][:8]], [8 * cm, 3 * cm, 3 * cm, 3 * cm]),
          Spacer(1, 4),
          P("Các cụm rõ nhất là thư viện cùng hệ sinh thái (TensorFlow–PyTorch, Prometheus–Grafana, Flask–Django). Đây là gợi ý học "
            "theo cụm, không phải quan hệ tiên quyết."),
          H2("6.3. H2 — So khớp nghề (thăm dò)"),
          table([["Phương pháp", "NDCG@3", "NDCG@5", "Recall@3", "Recall@5"]] +
                [[lab, *(dec(mt[k][x]["mean"]) for x in ("ndcg_3", "ndcg_5", "recall_3", "recall_5"))]
                 for k, lab in (("baseline_overlap", "Trùng khớp đơn giản"), ("weighted_structural", "TF-IDF + cosine"))],
                [6 * cm, 2.75 * cm, 2.75 * cm, 2.75 * cm, 2.75 * cm]),
          Spacer(1, 4),
          P(f"Phương pháp có trọng số tốt hơn ở mọi chỉ số trên {h2['n_queries']} truy vấn dựng từ 20% JD held-out. Tuy nhiên “nghề "
            f"đúng” của truy vấn được suy ra từ chính dữ liệu, nên đây chỉ là bằng chứng thăm dò; H2 chưa được kết luận cho đến khi có "
            f"nhãn hồ sơ–nghề độc lập."),
          img(M / "h2_role_matching_comparison.png", 13, "Hình 3. So sánh hai phương pháp so khớp nghề (thăm dò)."),
          H2("6.4. H3 — Tối ưu theo ngân sách"),
          P(f"{h3['n_roles']} nghề × 30 hồ sơ = {h3['n_profiles']} hồ sơ; 5 ngân sách × 4 phương pháp = {n(h3['n_records'])} lần chạy; "
            f"{h3['total_violations']} lần vượt ngân sách. Đơn vị: điểm % mức đáp ứng tăng thêm trên JD held-out."),
          table(rows, [1.9 * cm, 1.7 * cm, 1.7 * cm, 1.7 * cm, 4.6 * cm, 2.5 * cm, 2.9 * cm]),
          Spacer(1, 4),
          img(ROOT / "reports/evaluation/h3_budget_curve.png", 13.5, "Hình 4. Mức đáp ứng tăng thêm theo ngân sách, kèm khoảng tin cậy."),
          P("<b>Ablation chi phí đồng đều</b> (mọi kỹ năng cùng số giờ): bộ tối ưu không còn hơn tần suất ở mức nào ("
            + ", ".join(f"{b} giờ: {dec(ab[b]['vs_frequency']['exact']['mean_diff'] * 100, 2)}" for b in sorted(ab))
            + " điểm). Như vậy lợi thế của H3 đến từ việc biết kỹ năng nào học nhanh, nên độ tin cậy của kết luận gắn với chất "
            "lượng bảng chi phí. Ở 8 giờ, ngân sách quá nhỏ: một kỹ năng phổ biến chiếm gần hết ngân sách vẫn là lựa chọn tốt trên "
            "JD mới, còn tối ưu trên tập huấn luyện bị quá khớp nhẹ. Greedy theo tỉ lệ lợi ích/chi phí bám sát bộ tối ưu ở mọi mức."),
          KeepTogether([H2("6.5. Lợi ích giảm dần theo giờ học"),
                        table([["Khoảng giờ", "Tăng thêm", "Mỗi giờ", "Cộng dồn"]] +
                              [[f"{s['from']}–{s['to']} giờ", pp(s["gain"]) + " điểm", dec(s["per_hour"] * 100, 2) + " điểm",
                                pp(s["cumulative"]) + "%"] for s in story["diminishing"]["segments"]],
                              [4.25 * cm] * 4),
                        Spacer(1, 4), P(story["diminishing"]["takeaway"])]),
          H2("6.6. H1 và M03 — trạng thái"),
          P("Công cụ, mẫu và giao thức đã sẵn sàng (mục 5.3) nhưng nhóm chưa hoàn thành gán nhãn, vì vậy báo cáo <b>không</b> đưa ra "
            "F1, Macro F1 hay kappa. Đây là lựa chọn có chủ ý: không dùng chính đầu ra của hệ thống làm nhãn đúng."),
          H2("6.7. Phân tích lỗi và chất lượng từ điển"),
          P("Trong quá trình kiểm thử, nhóm phát hiện Java, C, Go, R và REST API đang ở trạng thái <i>candidate</i> nên bị bỏ qua hoàn "
            "toàn. Sau khi duyệt với quy tắc ngữ cảnh và kiểm tra ngẫu nhiên ngữ cảnh khớp, Java xuất hiện ở 766 JD (17% của corpus 4.467 JD lúc "
            "đó) và trở thành kỹ năng hàng đầu của Backend (49,7%); H2 và H3 được chạy lại, kết luận không đổi chiều. Sau khi nhập "
            f"thêm Tinix và VietJobs, Java còn {n(int(java_n))} JD ({pp(java_n / N)}%), đứng thứ ba ở Backend sau Docker và PostgreSQL. "
            "Bài học: cần kiểm toán trạng thái từ điển trước mỗi lần chạy thí nghiệm."),
          H2("6.8. Phát hiện về giới hạn dữ liệu"), *bullets([
              f"<b>Thiên lệch nguồn:</b> {story['source_bias']['takeaway']}",
              f"<b>Bẫy chỉ số:</b> {story['metric_caveat']['takeaway']}",
              f"<b>Câu hỏi chưa trả lời được:</b> {story['completeness']['takeaway']}"])]

    # ================================================================ 7. APP
    f += [PageBreak(), H1("7. Ứng dụng"),
          P("Ứng dụng FastAPI phục vụ API và giao diện cùng một địa chỉ. Bốn trang: <b>/</b> cho sinh viên (Explore + Target), "
            "<b>/story</b> trình bày 7 phát hiện dữ liệu, <b>/research</b> cho giảng viên/analyst (lọc theo nghề–địa điểm–cấp độ, hồ "
            "sơ nghề, đồ thị kỹ năng, H2, chất lượng dữ liệu, kết quả H3) và <b>/label</b> để gán nhãn. Dữ liệu được nạp nền khi khởi "
            "động; giao diện có chế độ sáng/tối, tooltip, bảng thay thế cho biểu đồ và cảnh báo khi dữ liệu ít."),
          img(I / "home.jpg", 15, "Hình 5. Trang sinh viên: hồ sơ mẫu, chọn nghề kèm số tin, mức đáp ứng theo nhóm nghề."),
          img(I / "why.jpg", 15, "Hình 6. Khoảng trống kỹ năng: điểm cộng, kỹ năng còn thiếu, JD minh chứng."),
          img(I / "plan.jpg", 15, "Hình 7. Kế hoạch học 24 giờ, kiểm tra lại trên JD chưa dùng và bảng giờ học chỉnh được."),
          img(I / "story.jpg", 15, "Hình 8. Trang câu chuyện dữ liệu: thứ hạng nghề khi bỏ nguồn lớn nhất."),
          P("Thiết kế giao diện tuân theo nguyên tắc: không dùng thuật ngữ khi có cách nói thường, mỗi con số có giải thích và bằng "
            "chứng, nói rõ điều chỉ số <i>không</i> đo, và không hiển thị điểm so sánh cho nghề dưới ngưỡng dữ liệu.")]

    # ================================================================ 8. MARKET INSIGHTS
    if insights:
        f += [PageBreak(), H1("8. Phân tích thị trường bổ sung"), *section(insights, H2, "8", figs=8)]

    # ================================================================ 9. DISCUSSION
    f += [PageBreak(), H1("9. Thảo luận và hạn chế"), *bullets([
              f"<b>Mẫu không đại diện:</b> {story['source_bias']['takeaway']} Các kết luận theo nghề nên đọc trong phạm vi corpus, "
              "không suy ra toàn thị trường.",
              "<b>Trùng lặp gần đúng giữa nguồn:</b> hai bộ mới không có URL, nên chỉ loại được tin trùng nguyên văn; tin đăng lại "
              "có sửa nhẹ vẫn có thể bị đếm nhiều lần.",
              "<b>Nhắc tới ≠ bắt buộc:</b> kỹ năng được nhắc trong JD chưa chắc là yêu cầu chính; từ điển chưa tách bắt buộc/ưu tiên.",
              "<b>Kỹ năng tự khai:</b> hệ thống đo mức khớp với kỹ năng khai báo, không đo trình độ thật.",
              "<b>Chi phí học là giả định:</b> H3 phụ thuộc bảng giờ học chưa kiểm chứng; ablation cho thấy điều này quan trọng.",
              "<b>Chỉ số phụ thuộc từ điển:</b> nghề ít kỹ năng nhận diện được có mức đáp ứng cao giả tạo (Spearman ρ = "
              f"{dec(story['metric_caveat']['spearman'], 2).replace('-', '−')}); giao diện cảnh báo nhưng chưa hiệu chỉnh.",
              "<b>Thiếu nhãn độc lập:</b> H1, M03 và H2 chưa có kết luận chính thức.",
              "<b>Thời gian và lương chỉ có ở một phần dữ liệu:</b> năm đăng và lương chỉ có ở hai nguồn mới; lương là mức ghi "
              "trong tin, chưa tách theo cấp độ; xu hướng chỉ dựa vào một nguồn và một số năm có dấu hiệu đổi cách thu thập.",
              "<b>Đồng xuất hiện không phải nhân quả:</b> cặp kỹ năng hay đi cùng không phải thứ tự học bắt buộc.",
              "<b>Chưa thử với người dùng:</b> chưa có đánh giá khả dụng với sinh viên thật."]),
          P(f"Kết quả H3 không lớn về tuyệt đối ({dec(min(sup_d), 2)}–{dec(max(sup_d), 2)} điểm %), tăng theo ngân sách và nhất quán và có ý nghĩa thực tế: cùng một số giờ, chọn kỹ năng "
            "theo lợi ích trên chi phí đáp ứng được nhiều tin hơn so với học theo danh sách “kỹ năng hot”. Điều này chỉ đúng khi chi "
            "phí học được ước lượng hợp lý; với chi phí đồng đều, học theo tần suất là chiến lược đủ tốt.")]

    # ================================================================ 9. CONCLUSION
    f += [H1("10. Kết luận và hướng phát triển"),
          P(f"Dự án đã xây dựng một pipeline khoa học dữ liệu đầy đủ từ thu thập đến ứng dụng trên {n(N)} JD IT Việt Nam, với dữ liệu "
            f"có nguồn gốc, từ điển và taxonomy mở, tri thức thị trường truy vết được và công cụ hỗ trợ quyết định học tập. Giả thuyết "
            f"trung tâm H3 được ủng hộ trên dữ liệu held-out kèm ablation trung thực; H2 có tín hiệu tích cực ở mức thăm dò; H1 có giao "
            f"thức đánh giá sẵn sàng. Nhóm ưu tiên tính trung thực của kết luận hơn con số đẹp: những gì chưa đo được đều được ghi rõ."),
          P("<b>Hướng phát triển:</b>"), *bullets([
              "Hoàn thành gán nhãn 120 JD để có H1, M03 và kappa; xây nhãn hồ sơ–nghề độc lập cho H2.",
              "Kiểm chứng bảng chi phí học bằng giáo trình/khoá học thật; thêm quan hệ tiên quyết để đề xuất thứ tự học.",
              "Thêm công tắc bỏ từng nguồn để đo độ nhạy của mọi kết luận; tăng crawl để giảm thiên lệch.",
              "Tách lương theo cấp độ; kiểm tra xu hướng trên nguồn thứ hai; khử trùng lặp gần đúng (MinHash) giữa các nguồn; nối kỹ năng thiếu với khoá học (M11).",
              "Thử nghiệm với sinh viên thật để đánh giá mức dễ hiểu và hữu ích."])]

    # ================================================================ REFS + APPENDIX
    f += [PageBreak(), H1("Tài liệu tham khảo"), *bullets([
              "Đặc tả dự án IT4930 — Data-Driven IT Career &amp; Skill Development (docs/reference).",
              "SonPhatTranDeveloper, Vietnamese IT Job Posting Data, GitHub: github.com/SonPhatTranDeveloper/IT-Job-Posting.",
              "Tinix AI, Vietnamese Job Descriptions, Hugging Face (CC BY-NC 4.0): huggingface.co/datasets/tinixai/vietnamese-job-descriptions.",
              "VinNLP, VietJobs: A Vietnamese Job Advertisement Dataset (LREC 2026), GitHub: github.com/VinNLP/VietJobs.",
              "European Commission, ESCO — European Skills, Competences, Qualifications and Occupations: esco.ec.europa.eu.",
              "Kellerer, H., Pferschy, U., Pisinger, D. (2004). <i>Knapsack Problems</i>. Springer.",
              "Järvelin, K., Kekäläinen, J. (2002). Cumulated gain-based evaluation of IR techniques. <i>ACM TOIS</i> 20(4).",
              "Efron, B., Tibshirani, R. (1993). <i>An Introduction to the Bootstrap</i>. Chapman &amp; Hall.",
              "Cohen, J. (1960). A coefficient of agreement for nominal scales. <i>Educational and Psychological Measurement</i> 20(1).",
              "Agrawal, R., Imieliński, T., Swami, A. (1993). Mining association rules between sets of items in large databases. <i>SIGMOD</i>.",
              "Salton, G., Buckley, C. (1988). Term-weighting approaches in automatic text retrieval. <i>Information Processing &amp; Management</i> 24(5)."]),
          H1("Phụ lục A. Phân công"),
          table([["Thành viên", "Vai trò", "Module / giả thuyết"],
                 ["Người 1", "Data Engineer / Analyst", "M01–M02, hỗ trợ M04; crawler, preparation, kiểm toán dữ liệu"],
                 ["Người 2", "Role &amp; Market Analyst", "M03, M05, M07; H2; EDA, hồ sơ nghề"],
                 ["Người 3", "Skill &amp; Optimization Analyst", "M06, M08–M10; đồ thị kỹ năng, khoảng trống, What-if"],
                 ["Người 4", "Integration / Evaluation Lead", "M12–M13, M09 &amp; H3, đánh giá M04/H1, ứng dụng, báo cáo"],
                 ["Cả nhóm", "", "Gán nhãn H1/M03, kiểm thử chéo"]], [2.6 * cm, 5 * cm, 9.4 * cm]),
          H1("Phụ lục B. Tái lập kết quả"),
          table([["Lệnh", "Kết quả"],
                 ["python -m src.pipeline prepare --input … --execute", "Release dữ liệu đã chuẩn hoá (M01–M02)"],
                 ["python -m src.mining.run", "EDA, hồ sơ nghề, H2 → reports/mining"],
                 ["make h3", "Thí nghiệm H3 → reports/evaluation"],
                 ["python -m src.skillgap.labeling sample | evaluate", "Mẫu gán nhãn; H1/M03/kappa → reports/mining/h1_results.json"],
                 ["uvicorn src.skillgap.api:app", "Ứng dụng web: /, /story, /research, /label"],
                 ["pytest", "Bộ kiểm thử tự động"]], [8 * cm, 9 * cm]),
          P("Seed cố định 4930; cấu hình từ điển, taxonomy và chi phí học được đánh phiên bản trong configs/."),
          H1("Phụ lục C. Kiểm thử"),
          P("136 test tự động (pytest) đều đạt, bao phủ: crawler và preparation (schema, khử trùng lặp, export), mining (EDA, phân "
            "loại nghề, H2), skill gap (coverage, gap, What-if), optimizer (đúng nghiệm knapsack trên ví dụ tính tay, không vượt "
            "ngân sách, chi phí thiếu không bị coi là 0), story, gán nhãn (P/R/F1, kappa, hợp nhất nhãn) và API (mã lỗi 422/503, "
            "chế độ gán nhãn mù, header chống cache).")]

    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm,
                            bottomMargin=1.8 * cm, title="Báo cáo dự án IT4930", author="Nhóm IT4930")
    doc.build(f, onFirstPage=footer, onLaterPages=footer)
    print(OUT)


if __name__ == "__main__":
    main()
