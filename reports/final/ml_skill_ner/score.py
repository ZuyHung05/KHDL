"""So từ điển với JobBERT trên nhãn tham chiếu do LLM tạo (52 JD). Ngưỡng embedding chọn trên dev, báo trên test."""
import json, random, sys
from collections import Counter
sys.path.insert(0, '.')
from src.skillgap.labeling import build_extractors
D = '/private/tmp/claude-501/s/504808950617/scratchpad/mlx/'
data = json.load(open(D + 'eval.json')); SP = sys.argv[1] if len(sys.argv) > 1 else 'spans.json'
spans = json.load(open(D + SP)); names = json.load(open(D + SP.replace('.json', '_names.json') if SP != 'spans.json' else D + 'span_names.json'))
ex, _ = build_extractors(); prop = ex['proposed']
def ml_dict(j): return set().union(*[prop(s['text']) for s in spans[j]]) if spans[j] else set()
def ml_emb(j, th): return {names[s['text']][0] for s in spans[j] if names[s['text']][1] >= th}
cache = {r['jd_id']: ml_dict(r['jd_id']) for r in data}
def prf(rows, f):
    tp = fp = fn = 0; per = []
    for r in rows:
        unc = set(r['uncertain']); g = set(r['ref']) - unc; p = f(r) - unc
        a, b, c = len(p & g), len(p - g), len(g - p); tp += a; fp += b; fn += c; per.append((a, b, c))
    P = tp / (tp + fp) if tp + fp else 0; R = tp / (tp + fn) if tp + fn else 0
    return P, R, (2 * P * R / (P + R) if P + R else 0), per
def f1(per):
    tp, fp, fn = map(sum, zip(*per)); return 2 * tp / (2 * tp + fp + fn)
dev = [r for r in data if r['split'] != 'test']; test = [r for r in data if r['split'] == 'test']
ths = [x / 100 for x in range(86, 98)]
best = max(ths, key=lambda th: prf(dev, lambda r: ml_emb(r['jd_id'], th))[2])
M = {'Từ điển': lambda r: set(r['dict']),
     'JobBERT + tên theo từ điển': lambda r: cache[r['jd_id']],
     f'JobBERT + tên theo embedding (ngưỡng {best})': lambda r: ml_emb(r['jd_id'], best),
     'Từ điển ∪ JobBERT-embedding': lambda r: set(r['dict']) | ml_emb(r['jd_id'], best)}
print(f'dev {len(dev)} JD, test {len(test)} JD; ngưỡng chọn trên dev: {best}')
res = {}
for name, f in M.items():
    P, R, F, per = prf(test, f); Pa, Ra, Fa, _ = prf(data, f); res[name] = per
    print(f'{name:45s} test P={P:.3f} R={R:.3f} F1={F:.3f} | cả 52: F1={Fa:.3f}')
rng = random.Random(4930); base = res['Từ điển']
for name in list(M)[1:]:
    other = res[name]; ds = []
    for _ in range(2000):
        idx = [rng.randrange(len(test)) for _ in test]
        ds.append(f1([other[i] for i in idx]) - f1([base[i] for i in idx]))
    ds.sort(); print(f'  F1({name}) − F1(từ điển): {f1(other)-f1(base):+.3f}, CI95 [{ds[50]:+.3f}; {ds[1949]:+.3f}]')
# từ điển bỏ sót mà JobBERT bắt được, và JobBERT báo thừa
fn_fix = Counter(); fp_ml = Counter()
for r in data:
    g = set(r['ref']) - set(r['uncertain']); e = ml_emb(r['jd_id'], best)
    fn_fix.update((g - set(r['dict'])) & e); fp_ml.update(e - g - set(r['uncertain']))
print('Từ điển sót, JobBERT bắt được:', fn_fix.most_common(10))
print('JobBERT báo thừa nhiều nhất:', fp_ml.most_common(10))
unm = Counter(s['text'].lower() for v in spans.values() for s in v if names[s['text']][1] < best)
print('Đoạn JobBERT tìm ra nhưng không khớp tên nào (gợi ý cho từ điển):', unm.most_common(25))
