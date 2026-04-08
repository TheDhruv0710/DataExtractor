import csv
import logging
from pathlib import Path

log = logging.getLogger(__name__)


def save_csv(result, out_dir):
    paths = []
    for t in result.tables:
        path = out_dir / f"{result.doc_id}_table_{t.table_id}.csv"
        n = len(t.columns)
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(t.columns)
            for row in t.rows:
                w.writerow((list(row) + [""] * n)[:n])
        log.info("CSV  -> %s", path)
        paths.append(path)
    return paths
