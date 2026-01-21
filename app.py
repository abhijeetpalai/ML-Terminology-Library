import os
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, send_from_directory, abort
)
from werkzeug.utils import secure_filename

from config import Config


# ==========================
# App Factory
# ==========================
def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # Ensure folders exist
    os.makedirs(app.config["INSTANCE_DIR"], exist_ok=True)
    os.makedirs(app.config["UPLOAD_ROOT"], exist_ok=True)
    os.makedirs(app.config["IMAGE_DIR"], exist_ok=True)
    os.makedirs(app.config["PDF_DIR"], exist_ok=True)
    os.makedirs(app.config["OTHER_DIR"], exist_ok=True)

    # Initialize database
    init_db(app.config["DB_PATH"])

    # ==========================
    # Routes
    # ==========================
    @app.route("/")
    def index():
        q = (request.args.get("q") or "").strip().lower()
        tag = (request.args.get("tag") or "").strip().lower()

        items = fetch_items(app.config["DB_PATH"])

        if q:
            items = [
                it for it in items
                if q in (it["title"] or "").lower()
                or q in (it["description"] or "").lower()
                or q in (it["tags"] or "").lower()
            ]

        if tag:
            items = [it for it in items if tag in split_tags(it["tags"])]

        all_tags = sorted({t for it in items for t in split_tags(it["tags"])})

        return render_template(
            "index.html",
            items=items,
            q=q,
            tag=tag,
            all_tags=all_tags
        )

    @app.route("/upload", methods=["GET", "POST"])
    def upload():
        if request.method == "GET":
            return render_template("upload.html")

        title = (request.form.get("title") or "").strip()
        description = (request.form.get("description") or "").strip()
        tags = (request.form.get("tags") or "").strip()
        article_text = (request.form.get("article_text") or "").strip()
        file = request.files.get("file")

        if not title:
            flash("Title is required.", "danger")
            return redirect(url_for("upload"))

        if (not file or file.filename == "") and not article_text:
            flash("Upload a file or write an article.", "danger")
            return redirect(url_for("upload"))

        saved = None
        if file and file.filename:
            saved = save_upload(app, file)
            if saved is None:
                flash("Invalid file type.", "danger")
                return redirect(url_for("upload"))

        item_id = insert_item(
            db_path=app.config["DB_PATH"],
            title=title,
            description=description,
            tags=normalize_tags(tags),
            kind=saved["kind"] if saved else "article",
            stored_name=saved["stored_name"] if saved else None,
            original_name=saved["original_name"] if saved else None,
            rel_path=saved["rel_path"] if saved else None,
            mime=saved["mime"] if saved else None,
            article_text=article_text if article_text else None,
        )

        flash("Content uploaded successfully!", "success")
        return redirect(url_for("view_item", item_id=item_id))

    @app.route("/item/<int:item_id>")
    def view_item(item_id):
        item = fetch_item(app.config["DB_PATH"], item_id)
        if not item:
            abort(404)

        file_url = None
        download_url = None
        if item["rel_path"]:
            file_url = url_for("serve_upload", rel_path=item["rel_path"])
            download_url = url_for("download_upload", item_id=item_id)

        item["tags_list"] = split_tags(item["tags"])

        return render_template(
            "item.html",
            item=item,
            file_url=file_url,
            download_url=download_url
        )

    @app.route("/delete/<int:item_id>", methods=["POST"])
    def delete_item(item_id):
        item = fetch_item(app.config["DB_PATH"], item_id)
        if not item:
            abort(404)

        if item["rel_path"]:
            abs_path = os.path.join(app.config["UPLOAD_ROOT"], item["rel_path"])
            if os.path.exists(abs_path):
                os.remove(abs_path)

        delete_item_db(app.config["DB_PATH"], item_id)
        flash("Item deleted.", "info")
        return redirect(url_for("index"))

    @app.route("/uploads/<path:rel_path>")
    def serve_upload(rel_path):
        safe_root = Path(app.config["UPLOAD_ROOT"]).resolve()
        target = (safe_root / rel_path).resolve()

        if not str(target).startswith(str(safe_root)):
            abort(403)
        if not target.exists():
            abort(404)

        return send_from_directory(target.parent, target.name)

    @app.route("/download/<int:item_id>")
    def download_upload(item_id):
        item = fetch_item(app.config["DB_PATH"], item_id)
        if not item or not item["rel_path"]:
            abort(404)

        abs_path = os.path.join(app.config["UPLOAD_ROOT"], item["rel_path"])
        return send_from_directory(
            os.path.dirname(abs_path),
            os.path.basename(abs_path),
            as_attachment=True,
            download_name=item["original_name"]
        )

    return app


# ==========================
# File Upload Helpers
# ==========================
def save_upload(app, file):
    original_name = file.filename
    filename = secure_filename(original_name)

    ext = filename.rsplit(".", 1)[-1].lower()
    if not allowed_extension(app, ext):
        return None

    kind = detect_kind(app, ext)
    stored_name = f"{uuid.uuid4().hex}.{ext}"
    target_dir = get_target_dir(app, kind)

    abs_path = os.path.join(target_dir, stored_name)
    file.save(abs_path)

    rel_path = os.path.relpath(abs_path, app.config["UPLOAD_ROOT"]).replace("\\", "/")

    return {
        "kind": kind,
        "stored_name": stored_name,
        "original_name": original_name,
        "rel_path": rel_path,
        "mime": file.mimetype
    }


def allowed_extension(app, ext):
    return (
        ext in app.config["ALLOWED_IMAGE_EXT"]
        or ext in app.config["ALLOWED_PDF_EXT"]
        or ext in app.config["ALLOWED_OTHER_EXT"]
    )


def detect_kind(app, ext):
    if ext in app.config["ALLOWED_IMAGE_EXT"]:
        return "image"
    if ext in app.config["ALLOWED_PDF_EXT"]:
        return "pdf"
    return "other"


def get_target_dir(app, kind):
    if kind == "image":
        return app.config["IMAGE_DIR"]
    if kind == "pdf":
        return app.config["PDF_DIR"]
    return app.config["OTHER_DIR"]


# ==========================
# Tags Helpers
# ==========================
def normalize_tags(tags):
    if not tags:
        return ""
    return ",".join(sorted(set(t.strip().lower() for t in tags.split(",") if t.strip())))


def split_tags(tags):
    return [t.strip() for t in tags.split(",")] if tags else []


# ==========================
# Database Helpers
# ==========================
def init_db(db_path):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            tags TEXT,
            kind TEXT,
            stored_name TEXT,
            original_name TEXT,
            rel_path TEXT,
            mime TEXT,
            article_text TEXT,
            created_at TEXT
        );
        """)
        conn.commit()


def insert_item(db_path, **kwargs):
    kwargs["created_at"] = datetime.now().isoformat(timespec="seconds")
    keys = ",".join(kwargs.keys())
    placeholders = ",".join("?" for _ in kwargs)

    with sqlite3.connect(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            f"INSERT INTO items ({keys}) VALUES ({placeholders})",
            tuple(kwargs.values())
        )
        conn.commit()
        return cur.lastrowid


def fetch_items(db_path):
    with sqlite3.connect(db_path) as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM items ORDER BY id DESC")
        rows = cur.fetchall()
    return [dict_from_row(r) for r in rows]


def fetch_item(db_path, item_id):
    with sqlite3.connect(db_path) as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM items WHERE id=?", (item_id,))
        row = cur.fetchone()
    return dict_from_row(row) if row else None


def delete_item_db(db_path, item_id):
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM items WHERE id=?", (item_id,))
        conn.commit()


def dict_from_row(row):
    keys = [
        "id", "title", "description", "tags", "kind",
        "stored_name", "original_name", "rel_path",
        "mime", "article_text", "created_at"
    ]
    return dict(zip(keys, row))


# ==========================
# PRODUCTION ENTRY POINT
# ==========================
if __name__ == "__main__":
    app = create_app()
    app.run(host="0.0.0.0", port=10000)
