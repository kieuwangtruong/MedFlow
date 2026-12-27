# Đọc triệu chứng và gợi ý khoa tiếp nhận

Dịch vụ đọc mô tả triệu chứng tiếng Việt rồi trả về ba thứ: khoa nên tiếp nhận, có dấu hiệu nguy hiểm hay không, và mức độ khẩn. Mọi quyết định đều do mô hình đưa ra, không dùng luật if-else. Hệ thống không chẩn đoán bệnh và chưa được kiểm chứng lâm sàng.

## Luồng xử lý

```text
Mô tả + tuổi, giới, thai kỳ, triệu chứng đã tick, thời gian khởi phát, mức đau
        ↓  app/features.py: compose() (huấn luyện và chạy thật dùng chung một hàm)
Một encoder ONNX int8 với 3 đầu ra: 13 khoa, 16 loại dấu hiệu nguy hiểm, mức khẩn
        ↓  temperature và ngưỡng lưu trong models/intake/metadata.json
Nguy hiểm ≥ ngưỡng      → Cấp cứu, nhân viên xác nhận
Nguy hiểm ở vùng giữa   → giữ gợi ý khoa, gắn cờ cần nhân viên xác nhận
Còn lại                 → top 3 khoa, lọc theo quy định ở data/departments.csv
                          (dưới 16 tuổi: Nhi trước; người khai là nam không vào khoa Sản;
                          chỉ các khoa đang có phòng mở). Độ tin cậy thấp → Nội tổng quát
```

Backend vẫn giữ luật từ khóa trong `backend/src/modules/shared/red-flags.js` làm lưới an toàn, và luật này chỉ được nâng mức ưu tiên. Khi dịch vụ AI không trả lời, backend dùng luật đó để xử lý tạm.

## Mô hình

- Mô hình nền là `intfloat/multilingual-e5-small` (giấy phép MIT), bộ từ vựng thu gọn còn khoảng 26 nghìn mục tiếng Việt. Tệp int8 nặng 32,5 MB. Mỗi câu mất khoảng 12 ms trên một luồng CPU. Cả dịch vụ AI dùng khoảng 285 MB RAM.
- Dữ liệu huấn luyện là 40.598 câu tiếng Việt do Gemma 4 12B viết lại từ dữ kiện trong các bộ Kaggle có giấy phép (xem `ai/data_hub/README.md`) và kịch bản trong `ai/training/intake/`.
- So sánh trên kiểm chéo: multilingual-e5-small, ViHealthBERT 4 lớp và baseline TF-IDF với hồi quy logistic. Mô hình và ngưỡng chỉ được chọn dựa trên kiểm chéo.

Kết quả của bản int8 sẽ chạy thật (`reports/intake_evaluation.json`):

| Bộ kiểm tra | Kết quả |
|---|---|
| Kịch bản giữ lại để test (2.050 câu) | Đúng khoa ngay lựa chọn đầu 73%, trong ba lựa chọn đầu 95%. Bắt được 89% ca nguy hiểm, cộng vùng cần xác nhận là 96%. Báo động nhầm 16% |
| Mô tả bệnh giữ lại để test (1.382 câu) | Đúng khoa lựa chọn đầu 83%, trong ba lựa chọn đầu 96% |
| Phân loại khẩn của 4.919 lượt khám cấp cứu ở Hàn Quốc (KTAS, không dùng để huấn luyện) | AUROC 0,81 |
| ViMedical, 12.020 câu hỏi tiếng Việt (chỉ dùng để đo) | Đúng khoa lựa chọn đầu 56%, trong ba lựa chọn đầu 76% |
| Bộ câu thử thách do nhóm viết (123 câu) | Bắt 37/40 câu nguy hiểm (40/40 nếu tính vùng cần xác nhận), báo nhầm 8/83, đúng khoa 69/83. Mô hình cũ: 1/40 và 48/82 |

Bộ câu thử thách đã được xem nhiều lần trong lúc phát triển, nên chỉ có giá trị tham khảo.

## Huấn luyện lại

Chạy trong thư mục `ai/`, cần tài khoản Modal để dùng GPU:

```bash
python -m data_hub.download --eval
python -m training.intake.seeds
modal run -m training.intake.generate_modal
python -m training.intake.dataset
modal run -m training.intake.train_modal
python -m training.intake.evaluate     # chọn mô hình và ngưỡng, ghi models/intake/ và reports/
```

## Test

```bash
python -m pytest process_input_data/tests
```
