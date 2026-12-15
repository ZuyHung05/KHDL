"""Build reports/person4/BaoCao_Nguoi4.pdf (needs reportlab; numbers read from the repo's JSON outputs)."""
from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE / "BaoCao_Nguoi4.pdf"
FONTS = Path("/System/Library/Fonts/Supplemental")

pdfmetrics.registerFont(TTFont("Body", str(FONTS / "Arial.ttf")))
pdfmetrics.registerFont(TTFont("Body-Bold", str(FONTS / "Arial Bold.ttf")))
pdfmetrics.registerFont(TTFont("Body-It", str(FONTS / "Arial Italic.ttf")))
pdfmetrics.registerFont(TTFont("Body-BI", str(FONTS / "Arial Bold Italic.ttf")))
pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body-It", boldItalic="Body-BI")

INK, INK2, LINE, ACC, SOFT = (colors.HexColor(c) for c in ("#191919", "#555555", "#dddddd", "#257de0", "#eef4fc"))
S = {
    "title": ParagraphStyle("title", fontName="Body-Bold", fontSize=22, leading=28, textColor=INK, spaceAfter=10),
    "sub": ParagraphStyle("sub", fontName="Body", fontSize=12, leading=17, textColor=INK2),
    "h1": ParagraphStyle("h1", fontName="Body-Bold", fontSize=15, leading=20, textColor=INK, spaceBefore=14, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="Body-Bold", fontSize=11.5, leading=15, textColor=INK, spaceBefore=8, spaceAfter=4),
    "p": ParagraphStyle("p", fontName="Body", fontSize=10, leading=14.5, textColor=INK, spaceAfter=5),
    "li": ParagraphStyle("li", fontName="Body", fontSize=10, leading=14, textColor=INK, leftIndent=12, bulletIndent=2, spaceAfter=2),
    "cap": ParagraphStyle("cap", fontName="Body-It", fontSize=8.5, leading=11, textColor=INK2, alignment=TA_CENTER, spaceAfter=8),
    "cell": ParagraphStyle("cell", fontName="Body", fontSize=8.8, leading=11.5, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="Body-Bold", fontSize=8.8, leading=11.5, textColor=INK),
    "box": ParagraphStyle("box", fontName="Body", fontSize=9.8, leading=14, textColor=INK),
}


def P(t, s="p"):
    return Paragraph(t, S[s])


def bullets(items):
    return [Paragraph(t, S["li"], bulletText="•") for t in items]


def table(rows, widths, head=True, align_right_from=None):
    data = [[c if not isinstance(c, str) else Paragraph(c, S["cellb" if head and i == 0 else "cell"]) for c in r]
            for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
    st = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if head:
        st += [("BACKGROUND", (0, 0), (-1, 0), SOFT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, ACC)]
    t.setStyle(TableStyle(st))
    return t


def box(text):
    t = Table([[Paragraph(text, S["box"])]], colWidths=[17 * cm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("LINEBEFORE", (0, 0), (0, -1), 2.5, ACC),
                           ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 7),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return t


def img(path, width_cm, caption):
    from PIL import Image as PI
    w, h = PI.open(path).size
    w_pt = width_cm * cm
    return KeepTogether([Image(str(path), width=w_pt, height=w_pt * h / w), P(caption, "cap")])


def pp(x, d=1):
    return f"{x * 100:.{d}f}".replace(".", ",")


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Body", 8)
    canvas.setFillColor(INK2)
    canvas.drawString(2 * cm, 1.2 * cm, "IT4930 · Skill Gap Analysis · Báo cáo Người 4")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Trang {doc.page}")
    canvas.restoreState()


def main() -> None:
    h3 = json.loads((ROOT / "reports/evaluation/h3_results.json").read_text(encoding="utf-8"))
    h2 = json.loads((ROOT / "reports/mining/h2_results.json").read_text(encoding="utf-8"))
    story = json.loads(Path(__import__("sys").argv[1]).read_text(encoding="utf-8"))
    _argv = __import__("sys").argv
    insights = json.loads(Path(_argv[2]).read_text(encoding="utf-8")) if len(_argv) > 2 else None
    batch = json.loads((ROOT / "datasets/labels/batch.json").read_text(encoding="utf-8"))
    I = HERE / "img"
    f = []

    # ------------------------------------------------------------------ cover
    f += [Spacer(1, 3.2 * cm),
          P("Phân tích khoảng trống kỹ năng và lập kế hoạch học cho sinh viên IT", "title"),
          P("Báo cáo phần việc Người 4 — Skill Gap Analysis (M12–M13), Learning-plan Optimizer (M09), "
            "giả thuyết H3 và bộ công cụ đánh giá H1/M03", "sub"),
          Spacer(1, 0.8 * cm),
          table([["Học phần", "IT4930 — Data-Driven IT Career & Skill Development"],
                 ["Nhánh / commit", "feature/nguoi-4 · e4ef1ee, 780aefb"],
                 ["Ngày", "14/12/2026"],
                 ["Dữ liệu", f"{story['corpus']['n_eligible']:,} JD IT Việt Nam hợp lệ; từ điển kỹ năng v{story['corpus']['dictionary_version']}; "
                             f"taxonomy v{story['corpus']['taxonomy_version']}".replace(",", ".")],
                 ["Kiểm thử", "136 test tự động (pytest) đều đạt"]],
                [4 * cm, 13 * cm], head=False),
          Spacer(1, 1 * cm),
          box("<b>Tóm tắt.</b> Nhóm xây một ứng dụng web giúp sinh viên so kỹ năng của mình với "
              f"{story['funnel']['steps'][1]['n']:,}".replace(",", ".") + " tin tuyển dụng IT có kỹ năng nhận diện được, xem mình còn thiếu gì và "
              "nên học gì trong số giờ có hạn. Bộ tối ưu ngân sách (knapsack chính xác) tăng mức đáp ứng trên tập tin "
              "chưa dùng khi chọn nhiều hơn cách “học kỹ năng phổ biến nhất” ở 4/5 mức ngân sách, từ 16 đến 80 giờ "
              "(H3 được ủng hộ, khoảng tin cậy 95% không chứa 0); ở 8 giờ thì không. Bên cạnh đó, báo cáo trình bày 7 phát hiện về giới hạn của dữ liệu, "
              "một lỗi từ điển làm Java bị bỏ qua hoàn toàn (đã sửa), và quy trình gán nhãn tay để đo H1/M03 — phần "
              "này đang chờ nhóm gán nhãn nên chưa có số liệu."),
          PageBreak()]

    # ------------------------------------------------------------------ 1. scope
    funnel = story["funnel"]["steps"]
    f += [P("1. Dữ liệu và phạm vi", "h1"),
          P("Ứng dụng đọc trực tiếp <i>datasets/eligible_jds.csv</i> (đã lọc IT, Việt Nam, khử trùng lặp). Kỹ năng được "
            "trích bằng từ điển 169 kỹ năng (khớp alias có ranh giới từ, ưu tiên cụm dài nhất, quy tắc ngữ cảnh cho "
            "tên dễ nhầm như C). Mọi chỉ số chỉ tính trên các JD có ít nhất một kỹ năng nhận diện được (|J+|)."),
          table([["Bước lọc", "Số JD", "Tỷ lệ"]] +
                [[s["label"], f"{s['n']:,}".replace(",", "."), pp(s["share"]) + "%"] for s in funnel],
                [10 * cm, 3 * cm, 3 * cm]),
          Spacer(1, 6),
          P(story["funnel"]["takeaway"]),
          P("Mức đầy đủ của các trường quan trọng:", "h2"),
          table([["Trường", "Có dữ liệu", "Hệ quả"]] +
                [[c["label"], pp(c["present"], 0) + "%", c["impact"]] for c in story["completeness"]["fields"]],
                [4.2 * cm, 2.4 * cm, 10.4 * cm]),
          Spacer(1, 4),
          P("Ngày 15/12/2026 nhóm nhập thêm phần tin IT của hai bộ công khai Tinix (CC BY-NC 4.0) và VietJobs (MIT), nâng "
            "corpus từ 4.467 lên 14.999 JD. Năm đăng và lương chỉ có ở hai nguồn này và nằm ở bảng phụ "
            "<i>datasets/enrichment/market_fields.csv</i>; báo cáo chưa đưa ra kết luận về lương hay xu hướng theo thời gian.")]

    # ------------------------------------------------------------------ 2. product
    f += [PageBreak(), P("2. Ứng dụng cho sinh viên (M12–M13)", "h1"),
          P("Người dùng nhập kỹ năng đang có, chọn nghề muốn theo và (tuỳ chọn) kỹ năng muốn học. Ứng dụng trả lời ba câu hỏi: "
            "mình hợp nhóm nghề nào, nghề mục tiêu còn thiếu gì (kèm tin tuyển dụng thật làm bằng chứng), và với số giờ "
            "có hạn thì nên học gì."),
          P("<b>Mức đáp ứng</b> (coverage) của tập kỹ năng S với nhóm tin J+ là trung bình, trên từng tin j, của tỷ lệ "
            "|S ∩ R<sub>j</sub>| / |R<sub>j</sub>|, với R<sub>j</sub> là kỹ năng tin j yêu cầu. Chỉ số này đo mức khớp "
            "với yêu cầu ghi trong tin — không phải trình độ thật hay xác suất trúng tuyển; giao diện nói rõ điều đó."),
          img(I / "home.jpg", 15.5, "Hình 1. Trang chính: hồ sơ mẫu, ô nghề kèm số tin, mức đáp ứng theo nhóm nghề."),
          img(I / "why.jpg", 15.5, "Hình 2. Thẻ “Vì sao”: điểm cộng, kỹ năng đang kéo xuống, kèm tin tuyển dụng làm bằng chứng."),
          P("Cải tiến trải nghiệm trong đợt này", "h2")]
    f += bullets([
        "Server trả lời ngay và nạp dữ liệu nền (~30 giây với 4.467 JD, ~85 giây với 14.999 JD); trang hiện màn hình chờ thay vì đứng im.",
        "Bốn hồ sơ mẫu (Backend, Data, Frontend, DevOps) để người mới thử ngay.",
        "Bỏ thuật ngữ: “coverage” → “mức đáp ứng”, “knapsack/greedy/held-out” → tên dễ hiểu; công thức chuyển vào mục “Chi tiết kỹ thuật”.",
        "Ô chọn nghề hiện số tin của từng nghề và đánh dấu “ít dữ liệu” dưới ngưỡng 30 tin.",
        "Cảnh báo khi nghề có trung bình dưới 3 kỹ năng/tin (ví dụ UI/UX): mức đáp ứng ở đó dễ cao hơn thực tế.",
        "Sửa lỗi: đổi nghề không cập nhật, khôi phục hồ sơ đã lưu, thanh phân đoạn biến mất, số liệu trang Nghiên cứu.",
    ])

    # ------------------------------------------------------------------ 3. optimizer
    f += [PageBreak(), P("3. Lập kế hoạch học theo ngân sách (M09)", "h1"),
          P("Vì mức đáp ứng cộng dồn theo từng kỹ năng (mỗi kỹ năng đóng góp độc lập, trung bình trên các tin), bài toán "
            "“chọn tập kỹ năng tối đa mức đáp ứng mà tổng giờ học ≤ B” là <b>knapsack 0/1</b> và được giải chính xác bằng "
            "quy hoạch động theo giờ. Hai cách so sánh dùng cùng ngân sách: <b>chọn theo tần suất</b> (học kỹ năng phổ "
            "biến nhất trước) và <b>greedy</b> (lợi ích trên mỗi giờ)."),
          P("Để tránh “tự chấm điểm mình”, tập kỹ năng được chọn trên ~70% tin của nghề và đánh giá trên ~30% tin còn lại "
            "(tách theo cụm trùng lặp, hạt giống cố định). Số giờ mỗi kỹ năng lấy từ bảng giả định "
            "<i>learning_cost_assumptions.v1</i> (trạng thái <i>assumption_unverified</i>); kỹ năng chưa có giá không bao "
            "giờ được coi là 0 giờ và người dùng sửa được từng con số."),
          img(I / "plan.jpg", 15.5, "Hình 3. Kế hoạch 24 giờ cho hồ sơ Java/SQL/Git → Backend: 13,4% → 20,5% mức đáp ứng (REST API, Agile, Jira); "
              "bên dưới là kiểm tra lại trên tin chưa dùng và bảng số giờ chỉnh được.")]

    # ------------------------------------------------------------------ 4. H3
    rows = [["Ngân sách", "Tần suất", "Greedy", "Tối ưu", "Tối ưu − tần suất (CI 95%)", "Thắng/hoà/thua", "Kết luận"]]
    for b in h3["by_budget"]:
        m, v = b["methods"], b["vs_frequency"]["exact"]
        rows.append([f"{b['budget']} giờ", pp(m["frequency"]["mean_heldout_gain"], 2), pp(m["greedy"]["mean_heldout_gain"], 2),
                     pp(m["exact"]["mean_heldout_gain"], 2),
                     f"{'+' if v['mean_diff'] >= 0 else ''}{pp(v['mean_diff'], 2)} [{pp(v['ci95'][0], 2)}; {pp(v['ci95'][1], 2)}]",
                     f"{v['win']}/{v['tie']}/{v['loss']}", "ủng hộ" if b["h3_verdict"] == "supported" else "không ủng hộ"])
    f += [PageBreak(), P("4. Giả thuyết H3: tối ưu theo ngân sách tốt hơn học theo tần suất", "h1"),
          box("<b>H3.</b> Với cùng ngân sách giờ học, tập kỹ năng do bộ tối ưu chọn làm tăng mức đáp ứng trên tin "
              "<i>chưa dùng khi chọn</i> nhiều hơn tập chọn theo tần suất. Được ủng hộ nếu khoảng tin cậy bootstrap 95% "
              "của chênh lệch nằm hoàn toàn trên 0."),
          Spacer(1, 6),
          P(f"Thiết kế: {h3['n_roles']} nghề đủ mẫu × 30 hồ sơ giả lập/nghề (lấy từ tin của tập huấn luyện) = "
            f"{h3['n_profiles']} hồ sơ; 5 mức ngân sách × 4 phương pháp = {h3['n_records']:,} lần chạy; "
            f"{h3['total_violations']} lần vượt ngân sách.".replace(",", ".")),
          table(rows, [1.9 * cm, 1.7 * cm, 1.7 * cm, 1.7 * cm, 4.3 * cm, 2.7 * cm, 2.9 * cm]),
          P(f"Đơn vị: điểm % mức đáp ứng tăng thêm trên tập kiểm tra lại (trung bình {h3['n_profiles']} hồ sơ).", "cap"),
          img(ROOT / "reports/evaluation/h3_budget_curve.png", 14, "Hình 4. Mức đáp ứng tăng thêm theo ngân sách, bốn phương pháp, kèm khoảng tin cậy."),
          P("Đọc kết quả một cách thận trọng", "h2")]
    f += bullets([
        "Mức chênh nhỏ về tuyệt đối (+0,14 đến +1,46 điểm %) và tăng theo ngân sách. Ở 8 giờ bộ tối ưu kém tần suất "
        "0,16 điểm: ngân sách quá nhỏ, tối ưu trên tập huấn luyện bị quá khớp nhẹ.",
        "Greedy (lợi ích trên mỗi giờ) bám sát bộ tối ưu ở mọi mức: knapsack chỉ tối ưu trên tập huấn luyện, không đảm "
        "bảo tối ưu trên tin mới. Giá trị thực tế nằm ở việc <b>dùng thông tin chi phí</b>, không ở thuật toán chính xác.",
        "Thí nghiệm đối chứng đặt mọi kỹ năng cùng số giờ: khi đó bộ tối ưu không hơn tần suất ở mức nào (8–24 giờ: "
        "ngang; 40–80 giờ: kém một chút). Nghĩa là lợi thế đến từ việc biết kỹ năng nào rẻ.",
        "Số giờ học là giả định của nhóm, chưa được kiểm chứng — kết luận H3 phụ thuộc vào bảng này.",
    ])
    dim = story["diminishing"]
    f += [KeepTogether([P("Học thêm bao nhiêu giờ thì đáng?", "h2"),
          table([["Khoảng giờ", "Tăng thêm", "Mỗi giờ", "Cộng dồn"]] +
                [[f"{s['from']}–{s['to']} giờ", pp(s["gain"]) + " điểm", pp(s["per_hour"], 2) + " điểm", pp(s["cumulative"]) + "%"]
                 for s in dim["segments"]], [4 * cm, 4 * cm, 4 * cm, 4 * cm]),
          Spacer(1, 4), P(dim["takeaway"])])]

    # ------------------------------------------------------------------ 5. story
    sb = story["source_bias"]
    f += [PageBreak(), P("5. Câu chuyện dữ liệu: những điều dữ liệu nói và không nói", "h1"),
          P("Trang <i>/story</i> trình bày 7 phát hiện, mỗi phát hiện có số liệu, biểu đồ và bảng đi kèm. Tóm tắt:"),
          img(I / "story.jpg", 15.5, "Hình 5. Phát hiện 1: thứ hạng nghề thay đổi mạnh khi bỏ nguồn dữ liệu lớn nhất.")]
    pairs = story["skill_pairs"]["pairs"][:4]
    niche = story["core_vs_niche"]["niche"]
    f += bullets([
        f"<b>Nguồn quyết định nghề nào “hot”.</b> {sb['takeaway']}",
        f"<b>Ít JD dành cho sinh viên.</b> {story['funnel']['takeaway']}",
        f"<b>Câu hỏi chưa trả lời được.</b> {story['completeness']['takeaway']}",
        f"<b>Kỹ năng nền và đặc trưng.</b> {story['core_vs_niche']['takeaway']} Ví dụ đặc trưng: "
        + "; ".join(f"{n['role']}: {n['skills'][0]['skill']} (lift {str(n['skills'][0]['lift']).replace('.', ',')})" for n in niche[:5]) + ".",
        f"<b>Lợi ích giảm dần.</b> {dim['takeaway']}",
        f"<b>Cái bẫy của mức đáp ứng.</b> {story['metric_caveat']['takeaway']}",
        f"<b>Kỹ năng đi theo cụm.</b> " + "; ".join(
            f"{p['a']} → {p['b']} ({pp(p['confidence'], 0)}%)" for p in pairs) + ". " + (lambda t: t[:1].upper() + t[1:])(story["skill_pairs"]["takeaway"].split(":")[-1].strip()),
    ])

    # ------------------------------------------------------------------ 6. dictionary
    mt = h2["metrics"]
    f += [PageBreak(), P("6. Chất lượng từ điển kỹ năng: lỗi Java bị bỏ qua", "h1"),
          P("Khi làm hồ sơ mẫu, nhóm phát hiện <b>Java, C, Go, R và REST API</b> đang ở trạng thái <i>candidate</i> nên bộ "
            "trích xuất bỏ qua hoàn toàn; REST API còn bị khai báo hai lần. Java là kỹ năng phổ biến nhất của Backend, nên "
            "mọi phân tích Backend trước đó đều thiếu nó. Số liệu trong mục này đo trên corpus 4.467 JD tại thời điểm sửa; "
            "với 14.999 JD hiện tại, Java có 2.142 JD (14,3%) và đứng thứ ba ở Backend (43%) sau Docker và PostgreSQL."),
          table([["Kỹ năng", "Quy tắc sau khi duyệt", "Số JD bắt được"],
                 ["Java", "Đúng từ “java” (không khớp trong “JavaScript”)", "766 (17%)"],
                 ["C", "“C” đứng riêng chỉ tính khi gần programming / language / embedded", "71"],
                 ["Go", "Chỉ golang, go language/developer/engineer — không bao giờ “go” đơn", "125"],
                 ["R", "Chỉ r language, r programming, ngôn ngữ r", "3"],
                 ["REST API", "Gộp hai mục trùng", "451"]], [2.4 * cm, 11 * cm, 3.6 * cm]),
          Spacer(1, 4),
          P("Mỗi kỹ năng được kiểm tra bằng cách đọc ngữ cảnh ngẫu nhiên; không thấy bắt nhầm. R gần như không được đếm vì "
            "quy tắc cố ý chặt (bỏ qua “Python/R”). Ảnh hưởng sau khi chạy lại toàn bộ:"),
          table([["Chỉ số", "Trước", "Sau"],
                 ["JD có ≥ 1 kỹ năng (|J+|)", "2.873", "2.893"],
                 ["Số kỹ năng khác nhau", "159", "164"],
                 ["Top 3 toàn corpus", "Python, SQL, Agile", "Python, SQL, Java (26,5%)"],
                 ["Top 2 kỹ năng Backend", "Docker, PostgreSQL", "Java (49,7%), Docker"],
                 ["H2 NDCG@3 baseline / weighted", "0,536 / 0,594",
                  f"{str(round(mt['baseline_overlap']['ndcg_3']['mean'], 3)).replace('.', ',')} / "
                  f"{str(round(mt['weighted_structural']['ndcg_3']['mean'], 3)).replace('.', ',')}"],
                 ["H3 tối ưu − tần suất @80 giờ", "+1,83 điểm", "+2,82 điểm"]], [7 * cm, 5 * cm, 5 * cm]),
          Spacer(1, 4),
          P("H2 vẫn ở trạng thái khám phá (chưa có nhãn độc lập). Mỗi kỹ năng mới duyệt có ghi chú yêu cầu đối chiếu với bộ "
            "nhãn tay (mục 7) trước báo cáo cuối.")]

    # ------------------------------------------------------------------ 7. labels
    n_dev = sum(v == "dev" for v in batch["split"].values())
    f += [PageBreak(), P("7. Đánh giá H1 và M03 bằng nhãn tay", "h1"),
          P("Đặc tả yêu cầu đo trích xuất kỹ năng (H1, F1 ≥ 0,80) và phân loại nghề (M03, Macro F1) trên nhãn độc lập. "
            "Trước đợt này chưa có nhãn nào, nên các chỉ số này để trống. Nhóm xây công cụ để thu nhãn:"),
          table([["Thành phần", "Thiết kế"],
                 ["Mẫu", f"{batch['n']} JD phân tầng theo nghề × nguồn (hạt giống {batch['seed']}); "
                         f"{batch['overlap']} JD chung cho cả {len(batch['annotators'])} người để đo độ đồng thuận"],
                 ["Chia tập", f"{n_dev} JD dev (được dùng khi chỉnh quy tắc), {batch['n'] - n_dev} JD test (đóng băng, dùng để báo cáo)"],
                 ["Gán nhãn mù", "Trang /label chỉ hiện tiêu đề và đúng đoạn văn bản bộ trích xuất đọc, không hiện kết quả của hệ thống"],
                 ["Nhãn chuẩn", "Kỹ năng: ≥ một nửa số người chọn. Nghề: đa số tuyệt đối, hoà → ambiguous (loại khỏi M03)"],
                 ["H1", "So 3 bộ trích xuất: keyword (chỉ tên chuẩn), alias (mọi tên gọi, không quy tắc ngữ cảnh), "
                        "đề xuất (ngữ cảnh + cụm dài nhất). P/R/F1 micro & macro, CI bootstrap ghép cặp theo JD; < 30 JD test → không kết luận"],
                 ["M03", "Dùng lại hàm đánh giá của Người 2 trên nhãn nghề đã hợp nhất; xuất gold_roles.csv cho src.mining.run"],
                 ["Đồng thuận", "Cohen's kappa cho nghề và cho từng quyết định (JD × kỹ năng)"],
                 ["Thiếu từ điển", "Kỹ năng ngoài từ điển được ghi riêng → danh sách gợi ý bổ sung từ điển"]],
                [3.2 * cm, 13.8 * cm]),
          Spacer(1, 8),
          img(I / "label.jpg", 15, "Hình 6. Trang gán nhãn: danh sách JD (dấu sao = JD chung), văn bản JD, form chọn kỹ năng và nghề."),
          box("<b>Trạng thái:</b> công cụ và quy trình đã sẵn sàng, chưa có nhãn. Số liệu H1/M03/kappa sẽ có sau khi 4 thành "
              "viên gán khoảng 52 JD mỗi người (ước tính 1–1,5 giờ/người) và chạy <i>python -m src.skillgap.labeling evaluate</i>.")]

    # ------------------------------------------------------------------ 8. limits
    if insights:
        from insights_section import section
        f += [PageBreak(), P("8. Phân tích thị trường bổ sung", "h1"),
              *section(insights, lambda t: P(t, "h2"), "8", figs=6, short=True)]
    f += [PageBreak(), P("9. Hạn chế và hướng tiếp theo", "h1")]
    f += bullets([
        f"<b>Mẫu lệch nguồn:</b> {story['source_bias']['takeaway']} Hướng: nút bỏ nguồn để kiểm tra độ nhạy.",
        "<b>Trùng lặp gần đúng:</b> hai nguồn mới không có URL nên chỉ loại được tin trùng nguyên văn; cần khử trùng lặp gần đúng (MinHash).",
        "<b>Chi phí học là giả định:</b> H3 phụ thuộc bảng giờ học chưa kiểm chứng; cần đối chiếu với giáo trình/khoá học thật.",
        "<b>Chưa có nhãn tay:</b> H1, M03 và H2 chưa có kết luận chính thức.",
        "<b>Năm đăng và lương chưa đủ:</b> chỉ hai nguồn mới có (bảng phụ); chưa phân tích xu hướng hay thu nhập trên toàn corpus.",
        "<b>Mức đáp ứng phụ thuộc từ điển:</b> nghề ít kỹ năng nhận diện được có mức đáp ứng cao giả tạo (Spearman ρ = −0,79); "
        "giao diện đã cảnh báo nhưng chưa hiệu chỉnh.",
        "<b>Chưa thử với người dùng thật:</b> dự kiến cho 5 sinh viên dùng thử và thu phản hồi về độ dễ hiểu và mức hữu ích.",
    ])
    f += [P("Phụ lục: cách chạy lại", "h1"),
          table([["Lệnh", "Kết quả"],
                 ["uvicorn src.skillgap.api:app", "Ứng dụng web: /, /story, /research, /label"],
                 ["make h3", "reports/evaluation/h3_results.json, H3_REPORT.md, h3_budget_curve.png"],
                 ["python -m src.mining.run", "Báo cáo M03/M05/M07/H2 trong reports/mining"],
                 ["python -m src.skillgap.labeling evaluate", "reports/mining/h1_results.json, datasets/labels/gold_roles.csv"],
                 ["python -m src.skillgap.insights", "reports/evaluation/next_skill_results.json (PageRank held-out)"],
                 ["pytest", "136 test"]], [7 * cm, 10 * cm])]

    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm,
                            bottomMargin=1.8 * cm, title="Báo cáo Người 4 — Skill Gap Analysis", author="Nhóm IT4930")
    doc.build(f, onFirstPage=footer, onLaterPages=footer)
    print(OUT)


if __name__ == "__main__":
    main()
