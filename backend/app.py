import os
from pathlib import Path
from flask import Flask, jsonify, request

from .parser import parse_document
from .extractor import extract_from_parsed
from .database import init_db, save_extracted_document

# Базовая директория проекта (корень)
BASE_DIR = Path(__file__).resolve().parent.parent

# Пути к папкам
FRONTEND_DIR = BASE_DIR / "frontend"
UPLOADS_DIR = BASE_DIR / "uploads"
INSTANCE_DIR = BASE_DIR / "instance"

# Путь к файлу базы данных
DATABASE_PATH = INSTANCE_DIR / "data.sqlite3"


def create_app() -> Flask:
    """
    Фабрика приложения Flask.
    Создаёт и настраивает приложение (пути, БД, загрузка файлов).
    """
    app = Flask(
        __name__,
        static_folder=str(FRONTEND_DIR),  # отдаём фронтенд как статику
        static_url_path="",
    )

    # Базовые настройки приложения
    app.config["UPLOAD_FOLDER"] = str(UPLOADS_DIR)
    app.config["DATABASE_PATH"] = str(DATABASE_PATH)

    # Гарантируем, что нужные директории существуют
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

    # Инициализируем базу данных (создаём таблицы, если их нет)
    init_db(str(DATABASE_PATH))

    # ---------- Маршруты ----------

    @app.route("/", methods=["GET"])
    def index():
        """
        Отдаём простой HTML-интерфейс загрузки файла.
        Файл лежит в папке frontend/.
        """
        return app.send_static_file("index.html")

    @app.route("/health", methods=["GET"])
    def health():
        """
        Простой health-check для проверки, что сервер жив.
        """
        return jsonify({"status": "ok"}), 200

    @app.route("/upload", methods=["POST"])
    def upload():
        """
        Принимает файл договора, запускает парсер и извлечение данных.
        Возвращает JSON с данными и ID документа в БД.
        """
        if "file" not in request.files:
            return jsonify({"error": "Не найден файл в запросе (ожидается поле 'file')."}), 400

        file = request.files["file"]

        if file.filename == "":
            return jsonify({"error": "Имя файла пустое."}), 400

        # Простейшая нормализация имени файла;
        # при необходимости можно добавить werkzeug.utils.secure_filename.
        filename = file.filename
        save_path = UPLOADS_DIR / filename
        file.save(save_path)

        # Реальный (но всё ещё упрощённый) парсинг файла
        parsed = parse_document(str(save_path))

        # Извлечение данных (использует как эвристики, так и опциональный ML-шаг)
        extracted_document = extract_from_parsed(parsed, filename=filename)

        # Сохраняем результат в базу данных
        document_id = save_extracted_document(str(DATABASE_PATH), extracted_document)

        # Формируем JSON-ответ
        response_data = {
            "document_id": document_id,
            "document": extracted_document.to_dict(),
        }
        return jsonify(response_data), 200

    return app


# Точка входа для запуска через `python backend/app.py`
if __name__ == "__main__":
    flask_app = create_app()
    # Для разработки включаем debug. В продакшене лучше выключить.
    flask_app.run(host="0.0.0.0", port=5000, debug=True)

