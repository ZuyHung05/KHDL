"""Huấn luyện mô hình nhận diện kỹ năng (B/I/O) từ nhãn bạc của từ điển.

    python train_ner.py --data silver.jsonl --out skill_ner [--model intfloat/multilingual-e5-small]
                        [--epochs 1] [--batch 32] [--max-len 192] [--max-steps 0]

Chạy được trên CUDA (server GPU, dùng bf16 nếu card hỗ trợ), MPS (Mac) hoặc CPU; tự chọn thiết bị.
Đầu vào: mỗi dòng {"jd": ..., "text": ..., "spans": [[start, end], ...]}.
Chia train/val theo JD (10% JD làm val). In loss và F1 mức token trên val sau mỗi epoch.
"""
import argparse, json, math, random, time

import torch
from torch.utils.data import DataLoader
from transformers import AutoModelForTokenClassification, AutoTokenizer, get_linear_schedule_with_warmup

LABELS = ['O', 'B', 'I']


def device():
    if torch.cuda.is_available():
        return 'cuda'
    if torch.backends.mps.is_available():
        return 'mps'
    return 'cpu'


def encode(tok, rows, max_len):
    enc = tok([r['text'] for r in rows], truncation=True, max_length=max_len, padding=True,
              return_offsets_mapping=True, return_tensors='pt')
    offs = enc.pop('offset_mapping'); labels = torch.full(offs.shape[:2], -100, dtype=torch.long)
    for i, r in enumerate(rows):
        prev_end = None
        for k, (a, b) in enumerate(offs[i].tolist()):
            if a == b:                       # token đặc biệt hoặc đệm
                continue
            tag = 0
            for s, e in r['spans']:
                if a < e and b > s:          # token nằm trong một kỹ năng
                    tag = 1 if a <= s or prev_end is None or prev_end <= s else 2
                    break
            labels[i, k] = tag; prev_end = b
    enc['labels'] = labels
    return enc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--model', default='intfloat/multilingual-e5-small')
    ap.add_argument('--epochs', type=int, default=1); ap.add_argument('--batch', type=int, default=32)
    ap.add_argument('--max-len', type=int, default=192); ap.add_argument('--lr', type=float, default=5e-5)
    ap.add_argument('--max-steps', type=int, default=0, help='dừng sớm sau số bước này (để đo tốc độ)')
    ap.add_argument('--seed', type=int, default=4930)
    a = ap.parse_args()
    random.seed(a.seed); torch.manual_seed(a.seed)
    rows = [json.loads(l) for l in open(a.data, encoding='utf-8')]
    jds = sorted({r['jd'] for r in rows}); random.shuffle(jds); val_jd = set(jds[:len(jds) // 10])
    train = [r for r in rows if r['jd'] not in val_jd]; val = [r for r in rows if r['jd'] in val_jd]
    dev = device()
    tok = AutoTokenizer.from_pretrained(a.model)
    model = AutoModelForTokenClassification.from_pretrained(
        a.model, num_labels=3, id2label=dict(enumerate(LABELS)), label2id={l: i for i, l in enumerate(LABELS)}).to(dev)
    def collate(b): return encode(tok, b, a.max_len)
    dl = DataLoader(train, batch_size=a.batch, shuffle=True, collate_fn=collate, num_workers=0)  # num_workers=0: an toàn trên Windows
    steps = a.max_steps or a.epochs * len(dl)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01)
    sch = get_linear_schedule_with_warmup(opt, int(0.06 * steps), steps)
    print(f'thiết bị {dev}; train {len(train)} đoạn, val {len(val)} đoạn; {steps} bước', flush=True)
    step, t0 = 0, time.time()
    for ep in range(a.epochs):
        model.train()
        for batch in dl:
            batch = {k: v.to(dev) for k, v in batch.items()}
            with torch.autocast('cuda', dtype=torch.bfloat16, enabled=dev == 'cuda' and torch.cuda.is_bf16_supported()):
                loss = model(**batch).loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0); opt.step(); sch.step(); opt.zero_grad()
            step += 1
            if step % 50 == 0 or step == 10:
                rate = step / (time.time() - t0)
                print(f'bước {step}/{steps} loss {loss.item():.4f} · {rate:.2f} bước/s · còn ~{(steps - step) / rate / 60:.1f} phút', flush=True)
            if step >= steps:
                break
        evaluate(model, tok, val, dev, a)
        if step >= steps:
            break
    model.save_pretrained(a.out); tok.save_pretrained(a.out)
    print(f'đã lưu {a.out} sau {(time.time() - t0) / 60:.1f} phút', flush=True)


@torch.no_grad()
def evaluate(model, tok, val, dev, a):
    model.eval(); tp = fp = fn = 0
    for i in range(0, len(val), 64):
        b = encode(tok, val[i:i + 64], a.max_len); lab = b.pop('labels')
        pred = model(**{k: v.to(dev) for k, v in b.items()}).logits.argmax(-1).cpu()
        m = lab != -100; p = (pred > 0) & m; g = (lab > 0) & m
        tp += (p & g).sum().item(); fp += (p & ~g).sum().item(); fn += (~p & g).sum().item()
    f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
    print(f'val: F1 mức token so với nhãn bạc = {f1:.3f}', flush=True)
    model.train()


if __name__ == '__main__':
    main()
