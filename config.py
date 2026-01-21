import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-this")

    # Upload folders
    UPLOAD_ROOT = os.path.join(BASE_DIR, "uploads")
    IMAGE_DIR = os.path.join(UPLOAD_ROOT, "images")
    PDF_DIR = os.path.join(UPLOAD_ROOT, "pdfs")
    OTHER_DIR = os.path.join(UPLOAD_ROOT, "others")

    # Limit upload size (example: 50 MB)
    MAX_CONTENT_LENGTH = 50 * 1024 * 1024

    # SQLite database path (stored in /instance)
    INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
    DB_PATH = os.path.join(INSTANCE_DIR, "app.db")

    # Allowed extensions
    ALLOWED_IMAGE_EXT = {"png", "jpg", "jpeg", "webp", "gif"}
    ALLOWED_PDF_EXT = {"pdf"}
    ALLOWED_OTHER_EXT = {"txt", "md", "doc", "docx"}  # optional
