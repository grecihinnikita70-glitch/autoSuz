from dataclasses import dataclass, asdict, field
from typing import Any, Dict, List, Optional, Set


# Набор допустимых "типов поля" (field_type) для строгой валидации.
# При необходимости дополняется по мере развития схемы.
ALLOWED_FIELD_TYPES: Set[str] = {
    "contract_number",
    "date",
    "date_range",
    "inn",
    "kpp",
    "ogrn",
    "pledge",
    "coverage_amount",
    "premium",
    "person_name",
    "address",
    "phone",
    "email",
    "other",
}


def normalize_field_type(field_type: str) -> str:
    """
    Нормализует строку типа поля:

    - приводит к нижнему регистру;
    - удаляет лишние пробелы по краям.
    """
    return (field_type or "").strip().lower()


def is_valid_field_type(field_type: str) -> bool:
    """
    Проверяет, что тип поля входит в список допустимых.
    """
    ft = normalize_field_type(field_type)
    return ft in ALLOWED_FIELD_TYPES


def validate_field_type(field_type: str) -> str:
    """
    Валидирует тип поля и возвращает нормализованное значение.

    Если тип не поддерживается, выбрасывает ValueError.
    """
    ft = normalize_field_type(field_type)
    if ft not in ALLOWED_FIELD_TYPES:
        raise ValueError(
            f"Недопустимый тип поля '{field_type}'. "
            f"Ожидается одно из: {sorted(ALLOWED_FIELD_TYPES)}"
        )
    return ft


@dataclass
class ExtractedField:
    """
    Описание одного извлечённого фрагмента из договора.

    - value: нормализованное значение (то, что пойдёт в БД/интеграции)
    - field_type: тип сущности (contract_number, date, inn, pledge и т.п.)
    - source_text: исходный текстовый фрагмент, на основе которого сделано извлечение
    - page_number: номер страницы, на которой найдено поле (если известно)
    - confidence: уверенность модели/алгоритма в корректности значения (0..1)
    - start_pos / end_pos: позиция фрагмента в тексте для подсветки (как правило, в символах)
    """

    value: Any
    field_type: str
    source_text: str
    page_number: Optional[int]
    confidence: float
    start_pos: Optional[int] = None
    end_pos: Optional[int] = None

    def __post_init__(self) -> None:
        """
        Базовая валидация типов полей и координат.
        """
        # Валидируем и нормализуем тип поля.
        self.field_type = validate_field_type(self.field_type)

        if self.confidence < 0.0 or self.confidence > 1.0:
            raise ValueError("confidence должен быть в диапазоне [0.0, 1.0].")

        if self.start_pos is not None and self.start_pos < 0:
            raise ValueError("start_pos не может быть отрицательным.")
        if self.end_pos is not None and self.end_pos < 0:
            raise ValueError("end_pos не может быть отрицательным.")
        if (
            self.start_pos is not None
            and self.end_pos is not None
            and self.end_pos < self.start_pos
        ):
            raise ValueError("end_pos не может быть меньше start_pos.")

    def to_dict(self) -> Dict[str, Any]:
        """
        Удобный метод для сериализации в JSON через dict.
        """
        return asdict(self)


@dataclass
class ExtractedDocument:
    """
    Описание результатов извлечения для всего документа.

    - single_fields: словарь one-to-one полей {field_name: ExtractedField}
      (например, contract_number, основной страхователь и т.п.)
    - multiple_fields: словарь one-to-many полей {field_name: [ExtractedField, ...]}
      (например, список выгодоприобретателей, списка залогов и т.п.)
    - metadata: произвольные метаданные (имя файла, кол-во страниц, версия модели и т.д.)
    """

    single_fields: Dict[str, ExtractedField] = field(default_factory=dict)
    multiple_fields: Dict[str, List[ExtractedField]] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def add_single(self, field_name: str, field_obj: ExtractedField) -> None:
        """
        Добавляет/заменяет одиночное поле по имени.
        Последняя запись выигрывает (overwrite).
        """
        self.single_fields[field_name] = field_obj

    def add_multiple(self, field_name: str, field_obj: ExtractedField) -> None:
        """
        Добавляет элемент в список множественных полей.
        """
        if field_name not in self.multiple_fields:
            self.multiple_fields[field_name] = []
        self.multiple_fields[field_name].append(field_obj)

    def to_dict(self) -> Dict[str, Any]:
        """
        Сериализация в словарь, пригодный для jsonify / отдачи через API/фронтенд.
        """
        return {
            "single_fields": {
                name: field_obj.to_dict() for name, field_obj in self.single_fields.items()
            },
            "multiple_fields": {
                name: [f.to_dict() for f in fields]
                for name, fields in self.multiple_fields.items()
            },
            "metadata": self.metadata,
        }

