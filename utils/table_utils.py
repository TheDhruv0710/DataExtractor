from extractors.base import CellConf
from config import MIN_ROWS, MIN_COLS, MIN_FILL


def clean_cell(v):
    if v is None:
        return ""
    return str(v).strip().replace("\n", " ").replace("\r", "")


def clean_table(raw):
    # strip empty rows and normalise each cell
    rows = [[clean_cell(c) for c in r] for r in raw if r]
    rows = [r for r in rows if any(r)]
    if not rows:
        return [], []
    cols = rows[0]
    data = rows[1:]
    # fill blank header cells with placeholder names
    cols = [c if c else f"Column_{i+1}" for i, c in enumerate(cols)]
    return cols, data


def is_valid(cols, rows):
    if len(cols) < MIN_COLS:
        return False
    if len(rows) < MIN_ROWS - 1:
        return False
    total = len(cols) * max(len(rows), 1)
    filled = sum(1 for r in rows for c in r if c)
    return (filled / total) >= MIN_FILL if total else False


def get_confidence(cols, rows):
    if not rows:
        return 1.0, []
    n = len(cols)
    # per-column fill rate
    col_fill = [sum(1 for r in rows if i < len(r) and r[i]) / len(rows) for i in range(n)]
    overall = sum(col_fill) / len(col_fill) if col_fill else 0.0
    confs = []
    for ri, row in enumerate(rows):
        for ci, cell in enumerate(row):
            base = col_fill[ci] if ci < n else 0.5
            confs.append(CellConf(ri, ci, round(base if cell else base * 0.2, 4)))
    return round(overall, 4), confs
