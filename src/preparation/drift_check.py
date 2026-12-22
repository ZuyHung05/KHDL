"""Kiểm tra độ lệch của một đợt crawl so với mốc của bộ dữ liệu chung.

Không cần nhãn người: chỉ so các chỉ số mà máy tự tính được trên mỗi tin, để phát hiện
bộ tách văn bản hỏng (trang đổi giao diện), từ điển trích thiếu, hay nguồn đổi nội dung.

    # Tạo mốc từ bộ dữ liệu chung (chạy lại khi cố ý cập nhật từ điển hoặc dữ liệu):
    python -m src.preparation.drift_check --build-baseline \
        --input datasets/eligible_jds.csv --baseline configs/drift_baseline.json

    # Kiểm tra một đợt crawl:
    python -m src.preparation.drift_check --input <đợt>/eligible_public.csv \
        --baseline configs/drift_baseline.json --report <đợt>/drift_report.json --strict

Mức cảnh báo:
  warn  chỉ số lệch khỏi mốc quá sai số lấy mẫu; vẫn cho cập nhật, người xem lại sau.
  fail  dấu hiệu bộ tách hoặc bộ trích hỏng; với --strict, thoát mã 2 để workflow
        không gộp đợt này vào bộ dữ liệu chung.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

csv.field_size_limit(sys.maxsize)

UNKNOWN_ROLE = {'insufficient_evidence', 'generic_title_only'}
SHORT_TEXT_CHARS = 200
TOP_SKILLS = 40
MIN_GROUP_ROWS = 50        # nguồn có ít tin hơn trong mốc thì so với mốc chung
MIN_BATCH_ROWS = 20        # đợt ít tin hơn thì chỉ báo, không kết luận

RATES = {
    # chỉ số: (độ lệch tối thiểu để cảnh báo, ngưỡng tuyệt đối coi là hỏng)
    'empty_skill_rate': (0.10, 0.60),
    'short_text_rate': (0.10, 0.50),
    'unknown_role_rate': (0.15, None),
}
MEAN_SKILLS_WARN = (0.6, 1.6)   # tỉ lệ so với mốc
MEAN_SKILLS_FAIL = 0.4
SKILL_SHIFT_WARN = 0.30          # khoảng cách biến thiên toàn phần giữa hai phân bố kỹ năng


def _skills(row: dict) -> list[str]:
    return [s.strip() for s in (row.get('skills') or '').split(';') if s.strip()]


def summarize(rows: list[dict]) -> dict:
    """Các chỉ số của một nhóm tin; không cần nhãn người."""
    n = len(rows)
    if not n:
        return {'n': 0}
    counts = [len(_skills(r)) for r in rows]
    mentions = Counter(s for r in rows for s in set(_skills(r)))
    return {
        'n': n,
        'empty_skill_rate': sum(c == 0 for c in counts) / n,
        'mean_skills': sum(counts) / n,
        'unknown_role_rate': sum((r.get('role_confidence') or '') in UNKNOWN_ROLE for r in rows) / n,
        'short_text_rate': sum(len((r.get('duties') or '') + (r.get('requirements') or '')) < SHORT_TEXT_CHARS
                               for r in rows) / n,
        'skill_share': {s: c / n for s, c in mentions.most_common(TOP_SKILLS)},
    }


def _read(path: Path) -> list[dict]:
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def build_baseline(rows: list[dict]) -> dict:
    by_source: dict[str, list[dict]] = {}
    for r in rows:
        by_source.setdefault(r.get('source_id') or 'unknown', []).append(r)
    return {'overall': summarize(rows),
            'by_source': {k: summarize(v) for k, v in sorted(by_source.items()) if len(v) >= MIN_GROUP_ROWS}}


def _skill_shift(a: dict, b: dict) -> float:
    """Khoảng cách biến thiên toàn phần giữa hai phân bố kỹ năng phổ biến (0 = giống hệt, 1 = khác hẳn)."""
    keys = set(a) | set(b)
    ta, tb = sum(a.values()) or 1, sum(b.values()) or 1
    return 0.5 * sum(abs(a.get(k, 0) / ta - b.get(k, 0) / tb) for k in keys)


def compare(group: dict, ref: dict, label: str) -> list[dict]:
    """So một nhóm với mốc; trả về danh sách cảnh báo."""
    n, out = group['n'], []
    if n < MIN_BATCH_ROWS:
        return [{'group': label, 'metric': 'n', 'level': 'warn', 'value': n,
                 'message': f'chỉ có {n} tin, quá ít để so độ lệch'}]
    for metric, (min_gap, fail_at) in RATES.items():
        p, p0 = group[metric], ref[metric]
        tol = max(min_gap, 3 * math.sqrt(max(p0 * (1 - p0), 1e-4) / n))
        # chỉ chiều xấu đi mới đáng báo: ít tin rỗng hơn là tốt
        level = 'fail' if fail_at is not None and p >= fail_at else 'warn' if p - p0 > tol else None
        if level:
            out.append({'group': label, 'metric': metric, 'level': level, 'value': round(p, 4),
                        'baseline': round(p0, 4), 'tolerance': round(tol, 4)})
    ratio = group['mean_skills'] / ref['mean_skills'] if ref['mean_skills'] else 1.0
    if ratio < MEAN_SKILLS_FAIL or not MEAN_SKILLS_WARN[0] <= ratio <= MEAN_SKILLS_WARN[1]:
        out.append({'group': label, 'metric': 'mean_skills', 'level': 'fail' if ratio < MEAN_SKILLS_FAIL else 'warn',
                    'value': round(group['mean_skills'], 3), 'baseline': round(ref['mean_skills'], 3)})
    shift = _skill_shift(group['skill_share'], ref['skill_share'])
    if n >= MIN_GROUP_ROWS and shift > SKILL_SHIFT_WARN:   # dưới 50 tin, phân bố kỹ năng quá nhiễu
        out.append({'group': label, 'metric': 'skill_shift', 'level': 'warn', 'value': round(shift, 3),
                    'tolerance': SKILL_SHIFT_WARN})
    return out


def check(rows: list[dict], baseline: dict) -> dict:
    # Mỗi nguồn so với mốc của chính nguồn đó, vì các nguồn khác nhau nhiều (một đợt crawl chỉ có
    # vài nguồn, so với mốc chung sẽ báo nhầm). Nguồn chưa có mốc được gộp lại và so với mốc chung.
    known = baseline['by_source']
    by_source: dict[str, list[dict]] = {}
    for r in rows:
        by_source.setdefault(r.get('source_id') or 'unknown', []).append(r)
    groups = {'overall': summarize(rows), **{k: summarize(v) for k, v in sorted(by_source.items())}}
    alerts = []
    for source in sorted(by_source):
        if source in known:
            alerts += compare(groups[source], known[source], source)
    new = [r for s, rs in by_source.items() if s not in known for r in rs]
    if new:
        alerts += compare(summarize(new), baseline['overall'], 'nguồn chưa có mốc')
    status = 'fail' if any(a['level'] == 'fail' for a in alerts) else 'warn' if alerts else 'ok'
    if not rows:
        status = 'fail'
        alerts.append({'group': 'overall', 'metric': 'n', 'level': 'fail', 'value': 0, 'message': 'đợt crawl không có tin nào'})
    slim = {k: {m: (round(v, 4) if isinstance(v, float) else v) for m, v in g.items() if m != 'skill_share'}
            for k, g in groups.items()}
    return {'status': status, 'groups': slim, 'alerts': alerts}


def markdown(report: dict) -> str:
    icon = {'ok': 'ổn', 'warn': 'cần xem lại', 'fail': 'hỏng, không gộp'}[report['status']]
    lines = [f'### Độ lệch của đợt crawl: {icon}', '',
             '| Nhóm | Số tin | Tin không có kỹ năng | Kỹ năng/tin | Không rõ nghề | Văn bản quá ngắn |',
             '|---|---:|---:|---:|---:|---:|']
    for k, g in report['groups'].items():
        if g.get('n'):
            lines.append(f"| {k} | {g['n']} | {g['empty_skill_rate']:.1%} | {g['mean_skills']:.2f} | "
                         f"{g['unknown_role_rate']:.1%} | {g['short_text_rate']:.1%} |")
    if report['alerts']:
        lines += ['', '| Mức | Nhóm | Chỉ số | Giá trị | Mốc |', '|---|---|---|---:|---:|']
        lines += [f"| {a['level']} | {a['group']} | {a['metric']} | {a['value']} | {a.get('baseline', a.get('tolerance', ''))} |"
                  for a in report['alerts']]
    return '\n'.join(lines) + '\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--build-baseline', action='store_true')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--strict', action='store_true', help='thoát mã 2 khi có lỗi mức fail')
    args = parser.parse_args(argv)
    rows = _read(args.input)
    if args.build_baseline:
        args.baseline.parent.mkdir(parents=True, exist_ok=True)
        args.baseline.write_text(json.dumps(build_baseline(rows), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'đã ghi mốc từ {len(rows)} tin vào {args.baseline}')
        return 0
    report = check(rows, json.loads(args.baseline.read_text(encoding='utf-8')))
    text = markdown(report)
    print(text)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(text)
    return 2 if args.strict and report['status'] == 'fail' else 0


if __name__ == '__main__':
    raise SystemExit(main())
