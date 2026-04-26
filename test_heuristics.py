import json
from backend.parser import parse_document
from backend.extractor import _heuristic_extract

test_files = ["C:/Users/MrHB/Desktop/autoSUZ/contracts/1.docx", 
              "C:/Users/MrHB/Desktop/autoSUZ/contracts/2.docx", 
              "C:/Users/MrHB/Desktop/autoSUZ/contracts/10.docx"]
for file in test_files:
    print(f"\n===== {file} =====")
    parsed = parse_document(file)
    fields = _heuristic_extract(parsed)
    for name, field in fields:
        print(f"{name}: {field.value}")