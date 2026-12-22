"""Gán tên chuẩn cho mỗi đoạn chữ bằng embedding (multilingual-e5-small, đã có sẵn trên máy): tên gần nhất và độ tương đồng."""
import json, sys
from sentence_transformers import SentenceTransformer
d = sys.argv[1]
SP = sys.argv[2] if len(sys.argv) > 2 else 'spans.json'
spans = json.load(open(d + '/' + SP)); names = json.load(open(d + '/names.json'))
m = SentenceTransformer('intfloat/multilingual-e5-small', device='cpu')
labels = [(c, a) for c, al in names.items() for a in al]          # tên chuẩn và mọi alias
E_names = m.encode(['query: ' + a for _, a in labels], normalize_embeddings=True, batch_size=256)
uniq = sorted({s['text'] for v in spans.values() for s in v})
E_sp = m.encode(['query: ' + s for s in uniq], normalize_embeddings=True, batch_size=256)
sim = E_sp @ E_names.T
best = {u: (labels[i][0], float(sim[k, i])) for k, (u, i) in enumerate(zip(uniq, sim.argmax(1)))}
json.dump(best, open(d + '/' + (SP.replace('.json', '_names.json') if SP != 'spans.json' else 'span_names.json'), 'w'), ensure_ascii=False)
print(len(uniq), 'đoạn khác nhau; ví dụ:', list(best.items())[:8])
