import sqlite3
from pathlib import Path
from typing import Optional

from .models import ExtractedDocument, ExtractedField

# SQL-скрипт для создания таблиц, если их ещё нет.
DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    value TEXT,
    source_text TEXT,
    page INTEGER,
    confidence REAL,
    FOREIGN KEY (document_id) REFERENCES documents (id)
);
"""


def init_db(db_path: str) -> None:
    """
    Инициализация базы данных: создаёт файл и таблицы, если их нет.

    db_path — абсолютный или относительный путь до файла SQLite.
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(DB_SCHEMA)
        conn.commit()
    finally:
        conn.close()


def save_extracted_document(db_path: str, document: ExtractedDocument) -> int:
    """
    Сохраняет извлечённый документ и его поля в базу данных.

    Возвращает ID созданной записи в таблице documents.
    """
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()

        filename: Optional[str] = None
        if isinstance(document.metadata, dict):
            filename = document.metadata.get("filename")

        cursor.execute(
            "INSERT INTO documents (filename) VALUES (?)",
            (filename,),
        )
        document_id = cursor.lastrowid

        def _insert_field(field_name: str, field_obj: ExtractedField) -> None:
            """
            Локальный хелпер для вставки одной записи в таблицу fields.
            """
            value_str = str(field_obj.value) if field_obj.value is not None else None
            cursor.execute(
                """
                INSERT INTO fields
                (document_id, name, value, source_text, page, confidence)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    field_name,
                    value_str,
                    field_obj.source_text,
                    field_obj.page_number,
                    field_obj.confidence,
                ),
            )

        # Сохраняем single_fields
        for field_name, field_obj in document.single_fields.items():
            _insert_field(field_name, field_obj)

        # Сохраняем multiple_fields
        for field_name, field_list in document.multiple_fields.items():
            for field_obj in field_list:
                _insert_field(field_name, field_obj)

        conn.commit()
        return document_id
    finally:
        conn.close()

