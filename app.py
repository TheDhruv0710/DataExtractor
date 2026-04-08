import json
import shutil
import logging
from pathlib import Path
from flask import Flask, render_template, request, send_file, jsonify
from werkzeug.utils import secure_filename
from extractors.pipeline import run
from exporters.json_exp import save_json
from exporters.csv_exp import save_csv

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50MB max upload

UPLOAD_DIR = Path("temp/uploads")
OUTPUT_DIR = Path("temp/output")

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload():
    file = request.files.get("pdf")
    if not file or not file.filename:
        return jsonify({"error": "No file selected"}), 400
    if not file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF files are supported"}), 400

    filename = secure_filename(file.filename)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = UPLOAD_DIR / filename
    file.save(pdf_path)

    doc_id = pdf_path.stem
    doc_out = OUTPUT_DIR / doc_id
    # clear previous output for this doc
    if doc_out.exists():
        shutil.rmtree(doc_out)
    doc_out.mkdir(parents=True, exist_ok=True)

    try:
        result = run(pdf_path)
    except Exception as e:
        log.error("extraction failed: %s", e)
        return jsonify({"error": f"Extraction failed: {e}"}), 500

    save_json(result, doc_out)
    save_csv(result, doc_out)

    json_path = doc_out / f"{result.doc_id}_tables.json"
    data = json.loads(json_path.read_text(encoding="utf-8"))
    csv_files = [p.name for p in sorted(doc_out.glob("*.csv"))]

    return jsonify({
        "doc_id": result.doc_id,
        "table_count": len(result.tables),
        "csv_files": csv_files,
        "preview": data,
    })


@app.route("/download/json/<doc_id>")
def download_json(doc_id):
    # only allow simple alphanumeric doc ids to prevent path traversal
    if not doc_id.replace("_", "").replace("-", "").isalnum():
        return "Invalid id", 400
    path = OUTPUT_DIR / doc_id / f"{doc_id}_tables.json"
    if not path.exists():
        return "File not found", 404
    return send_file(path, as_attachment=True, download_name=f"{doc_id}_tables.json")


@app.route("/download/csv/<doc_id>/<filename>")
def download_csv(doc_id, filename):
    if not doc_id.replace("_", "").replace("-", "").isalnum():
        return "Invalid id", 400
    # make sure filename is safe and inside the expected folder
    safe_name = secure_filename(filename)
    path = OUTPUT_DIR / doc_id / safe_name
    if not path.exists() or path.suffix.lower() != ".csv":
        return "File not found", 404
    return send_file(path, as_attachment=True, download_name=safe_name)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
