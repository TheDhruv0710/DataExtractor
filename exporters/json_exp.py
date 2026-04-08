import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)


def save_json(result, out_dir):
    path = out_dir / f"{result.doc_id}_tables.json"
    path.write_text(json.dumps(result.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("JSON -> %s", path)
    return path
