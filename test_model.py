import sys
import json
from pathlib import Path
sys.path.insert(0, '.')
from backend.ner_model import InsuranceNER, default_adapter_path

# 1. Проверим, что лежит в папке модели
adapter_dir = default_adapter_path()
print(f"Папка модели: {adapter_dir}")
print("Файлы в папке:")
for f in Path(adapter_dir).iterdir():
    print(f"  {f.name}")

# 2. Посмотрим конфиг адаптера
config_file = Path(adapter_dir) / "adapter_config.json"
if config_file.exists():
    with open(config_file) as f:
        config = json.load(f)
    print(f"\nКлючи в adapter_config.json: {list(config.keys())}")
    if "id2label" in config:
        print(f"id2label: {config['id2label']}")
    if "label2id" in config:
        print(f"label2id: {config['label2id']}")

# 3. Загружаем модель
print("\nЗагружаем модель...")
ner = InsuranceNER(adapter_dir=adapter_dir)

# 4. Проверим, какие метки загрузились
print(f"Метки модели: {ner.id2label}")
print(f"Количество меток: {len(ner.id2label)}")

# 5. Тестовый текст
test_text = "ДОГОВОР № SGZPG-80070101601030VTB от 15.03.2024, ИНН 7701123456, договор залога № СВЛ/111111-111111-303"

print(f"\nТестовый текст: {test_text}")

# 6. Посмотрим на токенизацию
tokens = ner.tokenizer.tokenize(test_text)
print(f"Токенов: {len(tokens)}")
print(f"Первые 20 токенов: {tokens[:20]}")

# 7. Запустим модель
print("\nЗапускаем модель...")
entities = ner.extract_entities(test_text)
print(f"Найдено {len(entities)} сущностей:")
for e in entities:
    print(f"  {e['label']}: '{e['value']}' (conf={e['confidence']:.2f})")