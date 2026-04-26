# Пример Flask-приложения для извлечения данных из страховых договоров

Это минимальный, но уже рабочий каркас приложения для загрузки файлов договоров,
их парсинга и извлечения структурированных данных.

- PDF читаются через `pdfplumber`;
- DOCX читаются через `python-docx`;
- извлечение полей реализовано на эвристиках (регулярные выражения) + **опциональное** ML-извлечение
  на базе `transformers` (NER-пайплайн, включается по переменной окружения).

## Структура проекта

- `backend/` — бэкенд на Flask
  - `__init__.py` — помечает каталог как пакет Python
  - `app.py` — основное приложение Flask, маршруты `/`, `/health`, `/upload`
  - `parser.py` — реальный парсер PDF/DOCX/текста
  - `extractor.py` — эвристическое и (опционально) ML-извлечение полей договора
  - `models.py` — модели данных `ExtractedField` и `ExtractedDocument`
  - `database.py` — работа с SQLite (создание таблиц и сохранение результатов)
- `frontend/`
  - `index.html` — простая форма загрузки файла и отображения JSON-ответа
- `uploads/` — директория, куда складываются загруженные файлы (создаётся при старте)
- `instance/` — директория для файла `data.sqlite3` (база SQLite, создаётся при старте)
- `requirements.txt` — список зависимостей Python
- `README.md` — этот файл

## Требования

- Python 3.10+ (рекомендуется)
- pip (менеджер пакетов Python)

## Установка и запуск (Windows / PowerShell)

1. Клонируйте или скопируйте проект в нужную директорию.

2. (Рекомендуется) Создайте и активируйте виртуальное окружение:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Установите зависимости:

   ```powershell
   pip install -r requirements.txt
   ```

4. Запустите приложение Flask.

   **Вариант 1 — через переменную окружения:**

   ```powershell
   $env:FLASK_APP = "backend.app"
   $env:FLASK_ENV = "development"
   flask run --host=0.0.0.0 --port=5000
   ```

   **Вариант 2 — напрямую через Python:**

   ```powershell
   python .\backend\app.py
   ```

   При первом запуске директории `uploads/` и `instance/` будут созданы автоматически,
   а в `instance/data.sqlite3` появится база SQLite.

5. Откройте браузер и перейдите по адресу:

   ```text
   http://localhost:5000
   ```

   Вы увидите простую страницу загрузки файла. После отправки файла вы получите JSON
   с полями, извлечёнными из текста документа (эвристики + при необходимости ML).

## Как это работает

1. **Фронтенд** (`frontend/index.html`) отправляет файл на `POST /upload` как `multipart/form-data`.
2. **Бэкенд** (`backend/app.py`):
   - сохраняет файл в директорию `uploads/`,
   - вызывает `parse_document()` из `parser.py`:
     - если расширение `.pdf` — используется `pdfplumber`,
     - если `.docx` — используется `python-docx`,
     - иначе файл обрабатывается как обычный текст,
   - передаёт результат в `extract_from_parsed()` из `extractor.py`,
   - `extractor.py`:
     - всегда запускает эвристическое извлечение (регулярные выражения),
     - **дополнительно** может выполнить ML-извлечение (NER-пайплайн),
   - полученный `ExtractedDocument` сохраняется в SQLite через `database.py`,
   - возвращает JSON с ID документа и структурой извлечённых полей.

3. **Модели** в `models.py`:
   - `ExtractedField`:
     - `name` — имя поля (например, `policy_number`, `insured_person`),
     - `value` — нормализованное значение поля,
     - `source_text` — исходный фрагмент текста,
     - `page` — номер страницы (если применимо),
     - `confidence` — уверенность (0..1),
   - `ExtractedDocument`:
     - `fields` — список полей,
     - `metadata` — произвольные метаданные (файл, страницы, флаги извлечения и т.д.).

## Включение примера ML-извлечения

По умолчанию используется только эвристическое извлечение (регулярные выражения).
ML-слой отключён, чтобы не загружать модель и не тратить время/трафик.

### Включить ML-слой

1. Убедитесь, что зависимости `transformers` и `torch` установлены (они уже есть в `requirements.txt`).
2. Перед запуском приложения выставьте переменную окружения:

   ```powershell
   $env:USE_ML_EXTRACTOR = "1"
   # опционально указать свою модель:
   # $env:ML_MODEL_NAME = "dslim/distilbert-base-NER"
   ```

3. Запустите приложение, как описано выше.

При включённом ML-слое:

- `extractor.MLExtractor` создаёт NER-пайплайн HuggingFace (`token-classification`);
- именованные сущности добавляются в результат как дополнительные поля (`ml_<label>`).

> Обратите внимание: конкретная модель и маппинг сущностей подстраиваются под вашу задачу,
> текущая конфигурация — лишь рабочий пример.

## Полезные команды

- Проверить, что сервер жив:

  ```text
  GET http://localhost:5000/health
  ```

- Отправить файл через `curl` (пример для PowerShell / Git Bash):

  ```bash
  curl -X POST -F "file=@test.pdf" http://localhost:5000/upload
  ```

## Подготовка данных для NER и дообучение ruBERT

Добавлены скрипты для автоматической разметки реальных DOCX-договоров, генерации синтетики,
конвертации в BIO-формат и обучения `DeepPavlov/rubert-base-cased` через LoRA.

### Установить зависимости для обучения

```powershell
pip install -r requirements.txt
```

### 1) Авторазметка реальных договоров

Скрипт: `auto_label_real.py`

- читает все `.docx` из указанной папки;
- ищет сущности по regex (номер договора, дата, ИНН, страховая сумма, премия, номера залогов);
- сохраняет `labeled_data.jsonl` в формате:
  `{"text": "...", "entities": [{"start": 10, "end": 25, "label": "CONTRACT_NUMBER"}]}`;
- печатает по каждому файлу найденные сущности для быстрой проверки.

Пример запуска:

```powershell
python .\auto_label_real.py --input-dir "C:\path\to\Договора проекта" --output labeled_data.jsonl
```

### 2) Генерация синтетических примеров

Скрипт: `synthetic_generator_advanced.py`

- читает `labeled_data.jsonl`;
- для каждого реального договора генерирует 100-200 вариаций (настраивается флагами);
- заменяет значения сущностей (номера, даты, ИНН, суммы, залоги);
- автоматически пересчитывает `start/end`;
- сохраняет в `synthetic_labeled.jsonl`.

Пример запуска:

```powershell
python .\synthetic_generator_advanced.py --input labeled_data.jsonl --output synthetic_labeled.jsonl --min-per-doc 120 --max-per-doc 180
```

### 3) Конвертация в train/val для token classification

Скрипт: `convert_to_training_format.py`

- объединяет `labeled_data.jsonl` + `synthetic_labeled.jsonl`;
- токенизирует `DeepPavlov/rubert-base-cased`;
- строит BIO-метки (`O`, `B-...`, `I-...`) на уровне токенов;
- сохраняет `train.json` и `val.json`;
- выводит статистику по классам.

Пример запуска:

```powershell
python .\convert_to_training_format.py --real labeled_data.jsonl --synthetic synthetic_labeled.jsonl --train-out train.json --val-out val.json --val-ratio 0.2
```

### 4) Дообучение ruBERT с LoRA

Скрипт: `train_rubert_lora.py`

- загружает `DeepPavlov/rubert-base-cased`;
- применяет LoRA (`peft`);
- обучает на `train.json`, валидирует на `val.json`;
- сохраняет адаптер в `models/rubert_insurance_lora`;
- печатает метрики precision/recall/F1 по меткам.

Пример запуска:

```powershell
python .\train_rubert_lora.py --train-json train.json --val-json val.json --output-dir models/rubert_insurance_lora --epochs 4 --batch-size 8
```

### 5) Визуальная проверка разметки

Скрипт: `inspect_labels.py`

- выводит случайные примеры с ANSI-подсветкой сущностей в консоли.

Пример запуска:

```powershell
python .\inspect_labels.py --input labeled_data.jsonl --samples 5
```

### Рекомендуемый порядок запуска

1. `auto_label_real.py` — первичная разметка реальных документов.
2. Ручная проверка/правка `labeled_data.jsonl` (при необходимости).
3. `synthetic_generator_advanced.py` — расширение датасета.
4. `convert_to_training_format.py` — подготовка train/val.
5. `train_rubert_lora.py` — обучение и получение LoRA-адаптера.
6. `inspect_labels.py` — быстрая spot-check в любой момент.

#   a u t o S u z  
 