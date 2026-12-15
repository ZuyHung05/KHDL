"""Shared report section: market insights from the EDA, data-visualisation and link-analysis lectures.

Every number comes from the ``/api/insights`` payload (saved as JSON) and
``reports/evaluation/next_skill_results.json``; nothing is typed by hand."""
from __future__ import annotations

from pathlib import Path

from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, Spacer

from build_report import bullets, img, P, table

HERE = Path(__file__).resolve().parent
I = HERE / "img"


def _d(x, k=1) -> str:
    return f"{x:.{k}f}".replace(".", ",")


def _p(x, k=1) -> str:
    return _d(x * 100, k) + "%"


def sg(x, k) -> str:
    return ("+" if x >= 0 else "−") + _d(abs(x), k)


def _n(x) -> str:
    return f"{int(x):,}".replace(",", ".")


def section(ins: dict, h, num: str, *, figs: int = 0, short: bool = False) -> list:
    """``h(text)`` makes a sub-heading; ``num`` prefixes sub-headings (e.g. '6.9'); ``figs`` offsets figure numbers."""
    out: list = []
    fig = [figs]

    def F(path: Path, w: float, cap: str):
        fig[0] += 1
        return img(path, w, f"Hình {fig[0]}. {cap}")

    sal, tr, dens, cl, br, ns = (ins.get(k) or {} for k in ("salary", "trend", "source_density", "clusters", "bridges", "next_skill"))
    out += [P("Phần này áp dụng các kỹ thuật trong các bài giảng Phân tích thăm dò (L4), Trực quan hoá (L5–6) và Phân tích liên "
              "kết (L10–11) lên bộ dữ liệu chung. Các kỹ thuật Hadoop/MapReduce (L8) được cân nhắc nhưng không dùng: toàn bộ dữ "
              "liệu (~75 MB) nằm gọn trong bộ nhớ một máy, chi phí dựng cụm lớn hơn lợi ích."),
            table([["Kỹ thuật", "Bài", "Câu hỏi trả lời"],
                   ["Trung vị, tứ phân vị, độ lệch; box plot", "L4, L5–6", "Nghề nào được trả cao hơn?"],
                   ["Chuỗi theo thời gian, chuẩn hoá tỷ trọng", "L4, L5–6", "Kỹ năng nào đang lên/xuống?"],
                   ["Box plot số kỹ năng/tin theo nguồn", "L4", "Từ điển đọc thiếu ở đâu?"],
                   ["Heatmap nghề × kỹ năng", "L5–6", "Kỹ năng nền và kỹ năng đặc trưng"],
                   ["Cosine + SVD + k-means, NMI", "L4", "Kỹ năng có tự tách ra nghề không?"],
                   ["Betweenness centrality", "L10–11", "Kỹ năng cầu nối khi chuyển nghề"],
                   ["Personalized PageRank + đánh giá held-out", "L10–11", "Nên học gì tiếp, sát với hồ sơ?"]],
                  [6.2 * cm, 2.2 * cm, 8.6 * cm])]

    if sal.get("available"):
        rows = [["Nghề", "Số tin", "Q1", "Trung vị", "Q3"]] + [[r["role"], _n(r["n"]), _d(r["q1"]), _d(r["median"]), _d(r["q3"])]
                                                              for r in reversed(sal["roles"])]
        out += [h(f"{num}.1. Lương theo nghề"), P(sal["takeaway"]),
                F(I / "salary.jpg", 14.5, "Lương ghi trong tin theo nghề (triệu VND/tháng): hộp = Q1–Q3, vạch = trung vị.")]
        if not short:
            out += [table(rows, [6.5 * cm, 2.4 * cm, 2.6 * cm, 2.9 * cm, 2.6 * cm])]
    if tr.get("available"):
        rows = [["Kỹ năng", "Chiều", f"Tỷ trọng {tr['years'][0]} → {tr['years'][-1]}", "Đổi", "% tin nhắc (thô)"]]
        for lab, lst in (("tăng", tr["rising"]), ("giảm", tr["falling"])):
            for x in lst:
                rows.append([x["skill"], lab, f"{_p(x['share'][0])} → {_p(x['share'][-1])}", "×" + _d(x["ratio"], 2),
                             f"{_p(x['raw'][0], 0)} → {_p(x['raw'][-1], 0)}"])
        out += [h(f"{num}.2. Xu hướng kỹ năng 2022–2026"), P(tr["takeaway"]),
                KeepTogether([table(rows, [4.6 * cm, 1.6 * cm, 4.2 * cm, 2 * cm, 4.6 * cm]),
                              P("Chỉ giữ kỹ năng đổi cùng chiều ở ít nhất 3/4 bước năm; tỷ lệ so cặp năm đầu với cặp năm cuối để "
                                "một năm thu thập bất thường không quyết định kết quả.", "cap")])]
        if tr.get("emerging"):
            out += [P("Mới xuất hiện: " + ", ".join(f"{e['skill']} ({' → '.join(str(c) for c in e['counts'])} tin)"
                                                     for e in tr["emerging"]) + ".")]
    if dens.get("available") and not short:
        rows = [["Nguồn", "Số tin", "Không có kỹ năng", "Trung vị", "P90"]] + [
            [r["label"], _n(r["n"]), _p(r["zero_share"], 0), _d(r["median"], 0), _d(r["p90"], 0)] for r in dens["sources"]]
        out += [h(f"{num}.3. Từ điển đọc được bao nhiêu ở mỗi nguồn"), P(dens["takeaway"]),
                table(rows, [6.6 * cm, 2.4 * cm, 3.2 * cm, 2.4 * cm, 2.4 * cm])]
    if not short:
        out += [KeepTogether([h(f"{num}.4. Bản đồ nhiệt nghề × kỹ năng"),
                              F(I / "heatmap.jpg", 15, "Tỷ lệ tin của mỗi nghề nhắc từng kỹ năng; số trong ô khi ≥ 30%.")])]
    if cl.get("available"):
        rows = [["Cụm", "Số tin", "Kỹ năng nổi bật", "Nghề chính", "Tỷ lệ"]] + [
            [str(c["cluster"] + 1), _n(c["n"]), ", ".join(c["top_skills"][:3]), c["dominant_role"], _p(c["purity"], 0)]
            for c in cl["clusters"][:(8 if short else 16)]]
        out += [h(f"{num}.5. Gom cụm tin theo kỹ năng"), P(cl["takeaway"]),
                table(rows, [1.3 * cm, 1.9 * cm, 6.6 * cm, 5 * cm, 2.2 * cm]),
                P(f"TF-IDF nhị phân, khoảng cách cosine, SVD {cl['dims']} chiều (giữ {_p(cl['explained'])} phương sai), k-means++ "
                  f"k = {cl['k']}, hạt giống cố định. NMI = {_d(cl['nmi'], 2)}.", "cap")]
    if br.get("available"):
        rows = [["Kỹ năng", "Cầu nối", "Hạng tần suất", "Nghề có ≥ 10% tin yêu cầu"]] + [
            [s["skill"], _d(s["betweenness"], 3), f"#{s['freq_rank']}", ", ".join(s["roles"][:4]) or "—"] for s in br["skills"]]
        out += [h(f"{num}.6. Kỹ năng cầu nối"), P(br["takeaway"]),
                table(rows, [3.4 * cm, 2.4 * cm, 2.4 * cm, 8.8 * cm]),
                P(f"Đồ thị {br['n_nodes']} kỹ năng, {_n(br['n_edges'])} cạnh đồng xuất hiện; trọng số cosine, độ dài cạnh = 1/trọng số; "
                  "thuật toán Brandes.", "cap")]
    if ns:
        m = ns["methods"]
        name = {"frequency": "Tần suất chung", "role_frequency": "Tần suất theo nghề", "cooccurrence": "Tổng đồng xuất hiện",
                "ppr": "PageRank cá nhân hoá", "ppr_role": "PageRank × nhu cầu nghề"}
        rows = [["Phương pháp", "Hit@5", "Hit@10", "MRR"]] + [[name[k], _p(v["hit5"]), _p(v["hit10"]), _d(v["mrr"], 3)] for k, v in m.items()]
        dh, dm = ns["diff_hit5"], ns["diff_mrr"]
        vd = {"supported": "có ý nghĩa", "inconclusive": "chưa phân biệt được", "not_supported": "kém hơn"}
        out += [h(f"{num}.7. Gợi ý kỹ năng tiếp theo bằng PageRank cá nhân hoá"),
                P("Trên đồ thị kỹ năng, bước ngẫu nhiên luôn quay về các kỹ năng người dùng đang có; điểm dừng của nó đo mức “gần” "
                  "với hồ sơ. Để kiểm chứng, với mỗi tin ở tập held-out (tách theo cụm trùng lặp, "
                  f"{_n(ns['design']['n_queries'])} truy vấn) giấu một kỹ năng rồi đoán lại từ các kỹ năng còn lại; mọi thống kê chỉ "
                  "lấy từ tập huấn luyện."),
                table(rows, [7 * cm, 3.3 * cm, 3.3 * cm, 3.4 * cm]),
                P(f"PageRank × nhu cầu nghề so với baseline mạnh nhất của từng chỉ số — Hit@5 so với "
                  f"{name[dh.get('baseline', ns['best_baseline'])].lower()}: {sg(dh['mean'] * 100, 1)} điểm % "
                  f"(CI95 [{sg(dh['ci95'][0] * 100, 1)}; {sg(dh['ci95'][1] * 100, 1)}], {vd[dh['verdict']]}); MRR so với "
                  f"{name[dm.get('baseline', ns['best_baseline'])].lower()}: {sg(dm['mean'], 3)} "
                  f"(CI95 [{sg(dm['ci95'][0], 3)}; {sg(dm['ci95'][1], 3)}], {vd[dm['verdict']]}). PageRank thuần kém tần suất theo "
                  "nghề: biết nghề mục tiêu là thông tin mạnh nhất. Bản kết hợp không vượt được cách đếm đồng xuất hiện đơn giản; "
                  "ứng dụng vẫn dùng nó vì cho lời giải thích “đi cùng kỹ năng bạn đã có”, không phải vì chính xác hơn."),
                F(I / "next.jpg", 14, "Khung gợi ý học tiếp trên trang chính (hồ sơ Java/SQL/Git → Backend).")]
    out += [Spacer(1, 4)]
    return out
