import logging
from difflib import SequenceMatcher
from extractors.base import Table
from config import MERGE_COL_TOL, MERGE_SIM

log = logging.getLogger(__name__)


def _sim(a, b):
    # average string similarity between two equal-length lists
    if len(a) != len(b) or not a:
        return 0.0
    return sum(SequenceMatcher(None, str(x).lower(), str(y).lower()).ratio() for x, y in zip(a, b)) / len(a)


def _is_repeat_header(base, candidate):
    return candidate.rows and _sim(base.columns, [str(c) for c in candidate.rows[0]]) > 0.85


def _is_continuation(prev, curr):
    if curr.page_start != prev.page_end + 1:
        return False
    if abs(len(prev.columns) - len(curr.columns)) > MERGE_COL_TOL:
        return False
    if _is_repeat_header(prev, curr):
        return True
    return _sim(prev.columns, curr.columns) >= MERGE_SIM


def merge_tables(tables):
    if not tables:
        return tables
    merged = []
    absorbed = set()
    for i, t in enumerate(tables):
        if id(t) in absorbed:
            continue
        cur = t
        for j in range(i + 1, len(tables)):
            nxt = tables[j]
            if id(nxt) in absorbed:
                continue
            if not _is_continuation(cur, nxt):
                break
            log.info("merging table page %d into table page %d", nxt.page_start, cur.page_start)
            extra = nxt.rows[1:] if _is_repeat_header(cur, nxt) else nxt.rows
            cur = Table(
                table_id=cur.table_id, page_start=cur.page_start, page_end=nxt.page_end,
                title=cur.title, columns=cur.columns, rows=cur.rows + extra,
                bbox=cur.bbox, method=cur.method,
                accuracy=min(cur.accuracy, nxt.accuracy),
                cell_confs=cur.cell_confs + nxt.cell_confs,
            )
            absorbed.add(id(nxt))
        merged.append(cur)
    return merged
