"""Chạy mô hình đã huấn luyện trên 52 JD có nhãn tham chiếu, ghi các đoạn được đánh dấu là kỹ năng.

    python predict_spans.py --model skill_ner --data eval.json --out spans_trained.json
"""
import argparse, json, re

import torch
from transformers import AutoModelForTokenClassification, AutoTokenizer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', required=True); ap.add_argument('--data', required=True)
    ap.add_argument('--out', required=True); ap.add_argument('--max-len', type=int, default=192)
    a = ap.parse_args()
    dev = 'cuda' if torch.cuda.is_available() else 'mps' if torch.backends.mps.is_available() else 'cpu'
    tok = AutoTokenizer.from_pretrained(a.model)
    model = AutoModelForTokenClassification.from_pretrained(a.model).to(dev).eval()

    def segments(text):
        # giống lúc tạo nhãn bạc: theo dòng, mỗi đoạn tối đa 600 ký tự
        for line in re.split(r'\n+', text):
            for k in range(0, len(line), 600):
                if line[k:k + 600].strip():
                    yield line[k:k + 600]

    @torch.no_grad()
    def spans(seg):
        enc = tok(seg, truncation=True, max_length=a.max_len, return_offsets_mapping=True, return_tensors='pt')
        offs = enc.pop('offset_mapping')[0].tolist()
        prob = model(**{k: v.to(dev) for k, v in enc.items()}).logits[0].softmax(-1).cpu()
        lab = prob.argmax(-1).tolist(); res, cur = [], None
        for k, (s, e) in enumerate(offs):
            if s == e:
                continue
            tag = model.config.id2label[lab[k]]
            if tag != 'O' and cur is not None and (tag == 'I' or s == cur[1]):
                cur[1] = e
            elif tag != 'O':
                if cur: res.append(cur)
                cur = [s, e]
            else:
                if cur: res.append(cur)
                cur = None
        if cur: res.append(cur)
        return [{'text': seg[s:e].strip(), 'score': 1.0} for s, e in res if seg[s:e].strip()]

    data = json.load(open(a.data, encoding='utf-8'))
    out = {r['jd_id']: [x for seg in segments(r['text']) for x in spans(seg)] for r in data}
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False)
    print(f'{len(out)} JD, {sum(map(len, out.values()))} đoạn -> {a.out}')
    print('ví dụ:', [x['text'] for x in next(iter(out.values()))][:30])


if __name__ == '__main__':
    main()
