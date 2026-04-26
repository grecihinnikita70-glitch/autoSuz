import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from .models import ExtractedDocument, ExtractedField

logger = logging.getLogger(__name__)


def _aggregate_text(parsed_document: Dict[str, Any]) -> str:
    """
    Склеиваем текст всех страниц в одну строку.
    """
    pages = parsed_document.get("content_by_page", {}) or {}
    if not isinstance(pages, dict):
        return ""
    ordered_pages = [pages[k] for k in sorted(pages.keys())]
    return "\n".join(t or "" for t in ordered_pages)

def find_inn_strict(text: str, role: str) -> str | None:
    """
    Ищет ИНН строго по ключевому слову 'ИНН' в блоке,
    относящемся к указанной роли (страховщик / страхователь).
    """
    pos = text.lower().find(role.lower())
    if pos == -1:
        return None
    # Берём фрагмент длиной 500 символов, начиная с найденной позиции
    snippet = text[pos:pos+500]
    # Ищем именно "ИНН", затем пробелы/двоеточие и 10-12 цифр
    match = re.search(r'ИНН\s*(\d{10,12})', snippet, re.IGNORECASE)
    if match:
        return match.group(1)
    return None

def _heuristic_extract(parsed_document):
    results = []
    full_text = "\n".join(str(t) for t in parsed_document.get("content_by_page", {}).values())
    header = full_text[:2000]

    # 1. Номер договора
    # Ищем в начале документа (первые 3000 символов)
    header = full_text[:3000]
    # Шаблон для разных вариантов написания
    number_match = re.search(
        r'(?:ДОГОВОР|ПОЛИС)\s*(?:СТРАХОВАНИЯ)?\s*№\s*([A-ZА-Я0-9\s\-\/]+?)(?=\s+(?:от|г\.|$|«|»))',
        header,
        re.I
    )
    if number_match:
        raw_number = number_match.group(1).strip()
        # Удаляем лишние пробелы внутри номера
        contract_number = re.sub(r'\s+', ' ', raw_number)
        results.append(("contract_number", ExtractedField(
            value=contract_number,
            field_type="contract_number",
            source_text=number_match.group(0),
            page_number=1,
            confidence=0.95
        )))

    # 2. Дата договора
    # Ищем в том же заголовке, но исключаем контекст "Правил"
    date_match = None
    for pattern in [
        r'от\s*[«"]?(\d{1,2}[.\s]+[а-яА-Я]+[.\s]+\d{4})',  # "от 15 марта 2026"
        r'(\d{2}\.\d{2}\.\d{4})\s*г\.',                   # "15.03.2026 г."
        r'«(\d{1,2})»\s+([а-яА-Я]+)\s+(\d{4})',           # "«15» марта 2026"
    ]:
        match = re.search(pattern, header, re.I)
        if match:
            # Проверяем, что это не дата Правил
            snippet_before = header[max(0, match.start()-30):match.start()]
            if not re.search(r'правил|редакции', snippet_before, re.I):
                date_match = match
                break

    if date_match:
        date_value = date_match.group(0)
        results.append(("contract_date", ExtractedField(
            value=date_value,
            field_type="date",
            source_text=date_value,
            page_number=1,
            confidence=0.9
        )))
    # 3. ИНН страховщика и страхователя (строгая проверка)
    insurer_inn = find_inn_strict(full_text, 'страховщик')
    if insurer_inn:
        results.append(("insurer_inn", ExtractedField(
            value=insurer_inn,
            field_type="inn",
            source_text=f"ИНН {insurer_inn}",
            page_number=1,
            confidence=0.95
        )))

    insured_inn = find_inn_strict(full_text, 'страхователь')
    if insured_inn:
        results.append(("insured_inn", ExtractedField(
            value=insured_inn,
            field_type="inn",
            source_text=f"ИНН {insured_inn}",
            page_number=1,
            confidence=0.95
        )))

    # 4. Срок действия
    m = re.search(r'срок\s+действия.*?(\d{2}\.\d{2}\.\d{4})\s*[–\-]\s*(\d{2}\.\d{2}\.\d{4})', full_text, re.I)
    if m:
        results.append(("validity_period", ExtractedField(
            value=f"{m.group(1)} - {m.group(2)}",
            field_type="date_range",
            source_text=m.group(0),
            page_number=1,
            confidence=0.85
        )))

    # 5. Суммы
    m = re.search(r'Итого[:\s]*([\d\s]+[.,]\d{2})\s*.*?([\d\s]+[.,]\d{2})', full_text, re.I)
    if m:
        total_sum = m.group(1).replace(' ', '')
        total_premium = m.group(2).replace(' ', '')
        results.append(("total_sum", ExtractedField(
            value=total_sum,
            field_type="coverage_amount",
            source_text=m.group(0),
            page_number=1,
            confidence=0.9
        )))
        results.append(("total_premium", ExtractedField(
            value=total_premium,
            field_type="premium",
            source_text=m.group(0),
            page_number=1,
            confidence=0.9
        )))

   # 6. Залоги
    contract_number = None
    pledge_patterns = [r'СВЛ/\S+', r'СНЛ/\S+', r'КС-\S+', r'CHLI/\S+', r'№\s*\d+/\d+/\d+-\d+']
    seen = set()
    for pat in pledge_patterns:
        for match in re.finditer(pat, full_text, re.I):
            val = match.group().strip()
            val = val.rstrip('.,;')
            if contract_number is not None and val == contract_number:
                continue
            if len(val) < 8:
                continue
            if val not in seen:
                seen.add(val)
                results.append(("pledge_numbers", ExtractedField(
                    value=val,
                    field_type="pledge",
                    source_text=match.group(0),
                    page_number=1,
                    confidence=0.85
                )))

    return results

_NER_SINGLETON = None


def get_ner_model():
    """
    Ленивая загрузка NER модели ruBERT+LoRA.
    Отключается переменной окружения USE_ML=0.
    """
    global _NER_SINGLETON

    use_ml = os.getenv("USE_ML", "1")
    if use_ml in {"0", "false", "False"}:
        return None

    if _NER_SINGLETON is not None:
        return _NER_SINGLETON

    try:
        from .ner_model import InsuranceNER, default_adapter_path

        adapter_dir = os.getenv("LORA_ADAPTER_DIR", default_adapter_path())
        _NER_SINGLETON = InsuranceNER(adapter_dir=adapter_dir)
        logger.info("NER модель загружена из '%s'.", adapter_dir)
        return _NER_SINGLETON
    except Exception as e:
        logger.exception("Не удалось загрузить NER модель. Работаем без ML. Причина: %s", e)
        _NER_SINGLETON = None
        return None


def _map_ner_label_to_field(label: str) -> Optional[Tuple[str, str, bool]]:
    """
    Маппинг NER label -> (field_name, field_type, is_multiple)
    """
    mapping = {
        "CONTRACT_NUMBER": ("contract_number", "contract_number", False),
        "CONTRACT_DATE": ("contract_date", "date", False),
        "INN": ("inns", "inn", True),
        "TOTAL_SUM": ("total_sum", "coverage_amount", False),
        "PREMIUM": ("premium", "premium", False),
        "PLEDGE_NUMBER": ("pledge_numbers", "pledge", True),
    }
    key = (label or "").strip().upper()
    return mapping.get(key)


def _add_single_no_duplicate(doc: ExtractedDocument, field_name: str, field_obj: ExtractedField) -> None:
    """
    Добавляет одиночное поле, не перезаписывая эвристику.
    Если поле уже есть — заменяем только если ML увереннее.
    """
    existing = doc.single_fields.get(field_name)
    if existing is None:
        doc.add_single(field_name, field_obj)
        return
    if field_obj.confidence > existing.confidence:
        doc.add_single(field_name, field_obj)


def _add_multiple_dedup(doc: ExtractedDocument, field_name: str, field_obj: ExtractedField) -> None:
    """
    Добавляет множественное поле с дедупликацией по value/page/start/end.
    """
    existing_list = doc.multiple_fields.get(field_name, [])
    key = (str(field_obj.value), field_obj.page_number, field_obj.start_pos, field_obj.end_pos)
    for ex in existing_list:
        ex_key = (str(ex.value), ex.page_number, ex.start_pos, ex.end_pos)
        if ex_key == key:
            return
    doc.add_multiple(field_name, field_obj)


def extract_from_parsed(parsed_document: Dict[str, Any], filename: str) -> ExtractedDocument:
    """
    Комбинирует эвристическое и (опционально) ML-извлечение.
    """
    doc = ExtractedDocument()
    pages = parsed_document.get("content_by_page", {}) or {}

    # 1. Эвристики / regex → заполняем single_fields
    for field_name, field_obj in _heuristic_extract(parsed_document):
        if field_name == "pledge_numbers":
            _add_multiple_dedup(doc, field_name, field_obj)
        else:
            doc.add_single(field_name, field_obj)

    # 2. ML NER (опционально)
    ner = get_ner_model()
    if ner is not None:
        for page_num in sorted(pages.keys()):
            page_text = pages.get(page_num) or ""
            if not isinstance(page_text, str) or not page_text.strip():
                continue

            try:
                ents = ner.extract_entities(page_text)
                print(f"[DEBUG] Страница {page_num}: ML найдено {len(ents)} сущностей")
                for ent in ents:
                    print(f"  {ent['label']}: '{ent['value']}' (conf={ent['confidence']:.2f})")
            except Exception as e:
                logger.exception("NER ошибка на странице %s: %s", page_num, e)
                continue

            for ent in ents:
                mapped = _map_ner_label_to_field(str(ent.get("label", "")))
                if not mapped:
                    continue
                field_name, field_type, is_multiple = mapped
                start = ent.get("start")
                end = ent.get("end")
                value = ent.get("value", "")
                conf = float(ent.get("confidence", 0.5))
                if not isinstance(start, int) or not isinstance(end, int) or end <= start:
                    continue

                context_start = max(0, start - 30)
                context_end = min(len(page_text), end + 30)
                source_text = page_text[context_start:context_end].strip()

                field_obj = ExtractedField(
                    value=value,
                    field_type=field_type,
                    source_text=source_text,
                    page_number=int(page_num),
                    confidence=conf,
                    start_pos=start,
                    end_pos=end,
                )

                if is_multiple:
                    _add_multiple_dedup(doc, field_name, field_obj)
                else:
                    existing = doc.single_fields.get(field_name)
                    if existing is None or conf > existing.confidence:
                        doc.add_single(field_name, field_obj)
                        if existing:
                            print(f"[DEBUG] Заменяем {field_name} (эвристика {existing.confidence:.2f} -> ML {conf:.2f})")
                        else:
                            print(f"[DEBUG] Добавлено новое поле {field_name} из ML")

    # Метаданные документа
    doc.metadata = {
        "filename": filename,
        "pages": parsed_document.get("pages"),
        "parser_info": parsed_document.get("raw_metadata", {}),
        "extractor": {
            "heuristic": True,
            "ml_enabled": ner is not None,
        },
    }

    return doc