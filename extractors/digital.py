import re
import logging
from collections import Counter
import pdfplumber
from extractors.base import BBox, Table
from utils.table_utils import clean_table, is_valid, get_confidence
from config import PDF_LINES, PDF_LINES_STRICT

log = logging.getLogger(__name__)

# words with gap < this are in the same cell; tuned low to split "Amount Paid"-style merges
CELL_GAP = 8.0
# column x-positions cluster tolerance; wide enough to group right-aligned numbers with their header
CLUSTER_TOL = 40.0


def _title_above(page, bbox):
    # use full page width so title text outside table margin is not clipped
    _, y0, _, _ = bbox
    area = page.within_bbox((0, max(0.0, y0 - 60), float(page.width), y0))
    text = area.extract_text() or ""
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if lines and 3 < len(lines[-1]) < 200:
        return lines[-1]
    return None


def _is_data_value(text):
    t = text.strip()
    if re.search(r'\d{4}-\d{2}-\d{2}', t):        return True
    if re.search(r'^[\$]?[\d,]+\.?\d*$', t):       return True
    if re.search(r'^[A-Z]{2,}-\d+', t):            return True
    if re.search(r'^\d+\.?\d*%$', t):              return True
    return False


def _row_to_cells(row_words, gap):
    # group words in one row into cells; gap between cells must be >= gap param
    cx0, cx1, ct = row_words[0]['x0'], row_words[0]['x1'], row_words[0]['text']
    cells = []
    for w in row_words[1:]:
        if w['x0'] - cx1 >= gap:
            cells.append((cx0, cx1, ct.strip()))
            cx0, cx1, ct = w['x0'], w['x1'], w['text']
        else:
            cx1 = max(cx1, w['x1'])
            ct  += ' ' + w['text']
    cells.append((cx0, cx1, ct.strip()))
    return cells


def _is_prose(cells):
    if len(cells) == 1:
        return len(cells[0][2].split()) > 4
    joined = ' '.join(c[2] for c in cells)
    return len(joined.split()) > 8 and not any(_is_data_value(c[2]) for c in cells)


def _cluster_x(x_vals, tol):
    # group x-positions that are within tol of each other into column anchors
    xs = sorted(x_vals)
    clusters, cur = [], [xs[0]]
    for x in xs[1:]:
        if x - cur[-1] <= tol:
            cur.append(x)
        else:
            clusters.append(sum(cur) / len(cur))
            cur = [x]
    clusters.append(sum(cur) / len(cur))
    return clusters


def _extract_word_table(page, page_num):
    words = page.extract_words()
    if not words:
        return []

    for w in words:
        w['x0'] = float(w['x0']); w['x1'] = float(w['x1']); w['top'] = float(w['top'])

    # group words into visual rows
    words.sort(key=lambda w: w['top'])
    row_groups, cur = [], [words[0]]
    for w in words[1:]:
        if w['top'] - cur[0]['top'] > 8:
            row_groups.append(sorted(cur, key=lambda x: x['x0']))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        row_groups.append(sorted(cur, key=lambda x: x['x0']))

    if len(row_groups) < 2:
        return []

    rows_cells = [_row_to_cells(r, CELL_GAP) for r in row_groups]
    valid = [not _is_prose(r) for r in rows_cells]

    # largest contiguous non-prose block
    best_s, best_l, cs, cl = 0, 0, 0, 0
    for i, ok in enumerate(valid):
        if ok:
            if cl == 0: cs = i
            cl += 1
            if cl > best_l: best_s, best_l = cs, cl
        else:
            cl = 0

    if best_l < 2:
        return []

    candidate = rows_cells[best_s:best_s + best_l]

    # use only rows with the modal cell count to define column positions
    # this avoids phantom columns from prose/title rows with 1 cell
    modal = Counter(len(r) for r in candidate).most_common(1)[0][0]
    ref_rows = [r for r in candidate if len(r) == modal]

    if not ref_rows:
        return []

    # build column x anchors with wide tolerance to merge right-aligned numbers with header
    col_x = _cluster_x([c[0] for row in ref_rows for c in row], CLUSTER_TOL)
    n_cols = len(col_x)
    if n_cols < 2:
        return []

    def assign_cols(cells):
        row = [''] * n_cols
        for cx0, _, text in cells:
            ci = min(range(n_cols), key=lambda i: abs(col_x[i] - cx0))
            row[ci] = (row[ci] + ' ' + text).strip() if row[ci] else text
        return row

    grid = [assign_cols(r) for r in candidate]
    fill_counts = [sum(1 for c in r if c) for r in grid]
    min_fill = max(2, modal - 1)

    # pull title from the first sparse row (e.g. "Table B: Payments") before real data rows
    title = None
    for r, f in zip(grid, fill_counts):
        if f < min_fill:
            text = ' '.join(c for c in r if c).strip()
            if 3 < len(text) < 200:
                title = text
        else:
            break  # first data-like row reached

    # also check the non-prose row immediately before the candidate block
    if not title and best_s > 0 and valid[best_s - 1]:
        prev_text = ' '.join(c[2] for c in rows_cells[best_s - 1]).strip()
        if 3 < len(prev_text) < 200:
            title = prev_text

    # keep only rows with enough filled cells
    grid = [r for r, f in zip(grid, fill_counts) if f >= min_fill]

    if len(grid) < 2:
        return []

    cols = [c if c else f'Column_{i+1}' for i, c in enumerate(grid[0])]
    rows = grid[1:]

    if not is_valid(cols, rows):
        return []

    acc, confs = get_confidence(cols, rows)
    return [Table(0, page_num, page_num, title, cols, rows, None, 'word_cluster', acc, confs)]


def _pdfplumber_extract(page, page_num, settings, method):
    try:
        found = page.find_tables(settings)
    except Exception as e:
        log.debug("pdfplumber (%s) error: %s", method, e)
        return []
    results = []
    for t in found:
        try:
            cols, rows = clean_table(t.extract())
            if not is_valid(cols, rows):
                continue
            acc, confs = get_confidence(cols, rows)
            try:
                bbox = BBox(t.bbox[0], t.bbox[1], t.bbox[2], t.bbox[3], page_num)
            except Exception:
                bbox = None
            title = _title_above(page, t.bbox) if bbox else None
            results.append(Table(0, page_num, page_num, title, cols, rows, bbox, method, acc, confs))
        except Exception as e:
            log.warning("failed to process table (%s): %s", method, e)
    return results



def extract_digital(page, page_num):
    # 1. bordered tables via pdfplumber line strategies
    for settings, method in [(PDF_LINES, "pdfplumber_lines"), (PDF_LINES_STRICT, "pdfplumber_lines_strict")]:
        tables = _pdfplumber_extract(page, page_num, settings, method)
        if tables:
            return tables
    # 2. borderless tables via word-position clustering
    return _extract_word_table(page, page_num)
