# Mô hình nhận diện kỹ năng huấn luyện từ nhãn bạc

So sánh từ điển với một mô hình ML tiếng Việt. Không có mô hình trích kỹ năng tiếng Việt dùng sẵn,
nên mô hình được huấn luyện từ **nhãn bạc**: vị trí từ điển khớp kỹ năng trong 6.166 JD
(28.282 đoạn). 52 JD có nhãn tham chiếu và cụm trùng của chúng bị loại khỏi dữ liệu huấn luyện.
Mô hình nền: `intfloat/multilingual-e5-small` (cùng bộ từ vựng với XLM-R, đọc được tiếng Việt).

## Chạy trên server GPU (Windows, PowerShell, conda)

Giải nén `KHDL_skill_ner.zip` vào một thư mục, rồi trong thư mục đó:

```powershell
conda create -n skillner python=3.11 -y
conda activate skillner
pip install torch --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements.txt
python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"

python train_ner.py --data silver.jsonl --out skill_ner --epochs 2 --batch 32
python predict_spans.py --model skill_ner --data eval.json --out spans_trained.json
```

Dòng kiểm tra phải in `True` và tên card. Nếu in `False`, chọn bản torch khớp CUDA của máy
(`nvidia-smi` cho biết phiên bản; ví dụ `cu118` hoặc `cu124`). Lần đầu chạy sẽ tải mô hình nền
từ Hugging Face (khoảng 470 MB).

Chỉ cần mang về **`spans_trained.json`** (vài trăm KB). Không cần mang thư mục `skill_ner`.

## Chấm điểm (chạy trên máy có repo)

`score.py` và `embed_names.py` dùng mã của repo và các file `eval.json`, `names.json`.
`silver.py` là script đã tạo `silver.jsonl` từ bộ dữ liệu chung.
F1 tính được là độ khớp so với nhãn tham chiếu do LLM tạo, không phải độ chính xác đã kiểm chứng.
