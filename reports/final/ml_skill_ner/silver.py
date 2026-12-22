"""Nhãn bạc: vị trí từ điển khớp kỹ năng trong văn bản JD (cùng luật với extract_skills). Bỏ các JD có nhãn tham chiếu và cụm trùng của chúng."""
import json, random, re, sys, unicodedata
sys.path.insert(0, '.')
from src.mining.loader import load_skill_dictionary, DEFAULT_DICTIONARY, DEFAULT_DATASET, _context_ok
from src.skillgap.labeling import _load_df, jd_text
D = '/private/tmp/claude-501/s/504808950617/scratchpad/mlx/'
_, compiled, _, _ = load_skill_dictionary(DEFAULT_DICTIONARY)
def spans(norm):
    low = norm.casefold(); ms = []
    for p, sk, al in compiled:
        if al['text'].casefold() in low:
            ms += [(m.start(), m.end(), sk, al) for m in p.finditer(norm)]
    ms.sort(key=lambda x: (x[0], -(x[1] - x[0]), x[2]['skill_id'])); occ = []
    for s, e, sk, al in ms:
        if any(s < b and e > a for a, b in occ): continue
        if al.get('match_context') == 'context_required' and not _context_ok(norm, s, e, sk['skill_id']): continue
        occ.append((s, e))
    return sorted(occ)
df = _load_df(DEFAULT_DATASET)
ref = {r['jd_id'] for r in json.load(open(D + 'eval.json'))}
clusters = set(df.loc[df.jd_id.astype(str).isin(ref), 'duplicate_cluster_id'].dropna().astype(str))
keep = df[~df.jd_id.astype(str).isin(ref) & ~df.duplicate_cluster_id.astype(str).isin(clusters)].drop_duplicates('jd_id')
rng = random.Random(4930); ids = list(keep.jd_id.astype(str)); rng.shuffle(ids)
rows = keep.assign(jd_id=keep.jd_id.astype(str)).set_index('jd_id')
out = []; n_pos = n_neg = 0
for j in ids[:7000]:
    text = unicodedata.normalize('NFC', jd_text(rows.loc[j]))
    for line in re.split(r'\n+', text):
        if not line.strip(): continue
        for k in range(0, len(line), 600):                    # đoạn tối đa 600 ký tự
            seg = line[k:k + 600]
            sp = spans(seg)
            if not sp and rng.random() > 0.3: continue         # giữ 30% đoạn không có kỹ năng
            n_pos += bool(sp); n_neg += not sp
            out.append({'jd': j, 'text': seg, 'spans': sp})
with open(D + 'silver.jsonl', 'w') as f:
    for o in out: f.write(json.dumps(o, ensure_ascii=False) + '\n')
print(len(out), 'đoạn;', n_pos, 'có kỹ năng,', n_neg, 'không;', len(set(o['jd'] for o in out)), 'JD; loại', len(ref), 'JD tham chiếu và', len(clusters), 'cụm trùng')
