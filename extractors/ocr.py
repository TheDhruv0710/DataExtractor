import logging
import numpy as np
import cv2
from extractors.base import BBox, Table
from utils.table_utils import is_valid, get_confidence
from utils.image_proc import find_table_regions, preprocess
from config import OCR_DPI, OCR_LANG

log = logging.getLogger(__name__)

# lazy-loaded — easyocr Reader is slow to init, so we do it once on first use
_reader = None


def _get_reader(lang):
    global _reader
    if _reader is None:
        try:
            import easyocr
            log.info("loading EasyOCR model (first run downloads ~100MB)...")
            _reader = easyocr.Reader([lang], verbose=False)
        except ImportError:
            log.warning("easyocr not installed - run: pip install easyocr")
        except Exception as e:
            log.warning("easyocr failed to load: %s", e)
    return _reader


def _has_pymupdf():
    try:
        import fitz
        return True
    except ImportError:
        return False


def _pdf_page_to_image(pdf_path, page_num):
    # render a PDF page to a numpy image array using PyMuPDF (no Poppler needed)
    import fitz
    doc = fitz.open(str(pdf_path))
    page = doc[page_num - 1]
    mat = fitz.Matrix(OCR_DPI / 72.0, OCR_DPI / 72.0)
    pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    doc.close()
    return img


def _ocr_words(img, lang):
    # run EasyOCR on an image — returns list of (text, x0, y0, x1, y1, conf)
    reader = _get_reader(lang)
    if reader is None:
        return []
    try:
        results = reader.readtext(img)
    except Exception as e:
        log.warning("easyocr readtext failed: %s", e)
        return []
    words = []
    for (bbox, text, conf) in results:
        text = str(text).strip()
        if not text:
            continue
        x0 = min(p[0] for p in bbox)
        y0 = min(p[1] for p in bbox)
        x1 = max(p[0] for p in bbox)
        y1 = max(p[1] for p in bbox)
        words.append((text, float(x0), float(y0), float(x1), float(y1), float(conf)))
    return words


def _cluster_by_y(words, gap=15.0):
    # group words into rows by their vertical centre position
    keyed = sorted(words, key=lambda w: (w[2] + w[4]) / 2)
    rows = [[keyed[0]]]
    for w in keyed[1:]:
        cy = (w[2] + w[4]) / 2
        last_cy = (rows[-1][-1][2] + rows[-1][-1][4]) / 2
        if cy - last_cy <= gap:
            rows[-1].append(w)
        else:
            rows.append([w])
    return rows


def _cluster_by_x(x_vals, tol=30.0):
    # group x positions into column anchors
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


def _words_to_table(words, page_num):
    # convert flat list of OCR words into a Table using row/column clustering
    if not words:
        return None
    rows_of_words = _cluster_by_y(words)
    if len(rows_of_words) < 2:
        return None
    # sort words left-to-right within each row
    rows_of_words = [sorted(r, key=lambda w: w[1]) for r in rows_of_words]
    # build column anchors from all word x0 positions
    all_x0 = [w[1] for row in rows_of_words for w in row]
    col_x = _cluster_by_x(all_x0, tol=30.0)
    n_cols = len(col_x)
    if n_cols < 2:
        return None

    def assign(row_words):
        cells = [''] * n_cols
        for (text, x0, y0, x1, y1, conf) in row_words:
            ci = min(range(n_cols), key=lambda i: abs(col_x[i] - x0))
            cells[ci] = (cells[ci] + ' ' + text).strip() if cells[ci] else text
        return cells

    grid = [assign(r) for r in rows_of_words]
    cols = [c if c else f"Column_{i+1}" for i, c in enumerate(grid[0])]
    data = grid[1:]
    if not is_valid(cols, data):
        return None
    acc, confs = get_confidence(cols, data)
    return Table(0, page_num, page_num, None, cols, data, None, "ocr_words", acc, confs)


def _line_positions(binary, direction):
    h, w = binary.shape[:2]
    inv = cv2.bitwise_not(binary)
    if direction == "horizontal":
        kern = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 20), 1))
        opened = cv2.morphologyEx(inv, cv2.MORPH_OPEN, kern, iterations=2)
        sums = np.sum(opened, axis=1)
        raw = [i for i, s in enumerate(sums) if s > w * 0.25 * 255]
    else:
        kern = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, h // 20)))
        opened = cv2.morphologyEx(inv, cv2.MORPH_OPEN, kern, iterations=2)
        sums = np.sum(opened, axis=0)
        raw = [i for i, s in enumerate(sums) if s > h * 0.25 * 255]
    if not raw:
        return []
    clustered, group = [], [raw[0]]
    for p in raw[1:]:
        if p - group[-1] <= 6:
            group.append(p)
        else:
            clustered.append(int(np.mean(group)))
            group = [p]
    clustered.append(int(np.mean(group)))
    return clustered


def _extract_grid(binary, img, region, page_num, lang):
    # try to find a bordered grid in the region; OCR each cell if found
    rx, ry, rw, rh = region
    roi_bin = binary[ry:ry+rh, rx:rx+rw]
    roi_img  = img[ry:ry+rh, rx:rx+rw]
    h_lines = sorted(set(_line_positions(roi_bin, "horizontal")))
    v_lines = sorted(set(_line_positions(roi_bin, "vertical")))
    if len(h_lines) < 2 or len(v_lines) < 2:
        # no clear grid lines — fall back to word clustering on the region
        words = _ocr_words(roi_img, lang)
        return _words_to_table(words, page_num)
    # grid found — OCR each individual cell
    cells = []
    for ri in range(len(h_lines) - 1):
        row = []
        for ci in range(len(v_lines) - 1):
            r1, r2 = h_lines[ri], h_lines[ri+1]
            c1, c2 = v_lines[ci], v_lines[ci+1]
            if (r2-r1) < 5 or (c2-c1) < 5:
                row.append("")
                continue
            words = _ocr_words(roi_img[r1:r2, c1:c2], lang)
            row.append(' '.join(w[0] for w in words).strip())
        cells.append(row)
    if len(cells) < 2:
        return None
    cols = [c if c else f"Column_{i+1}" for i, c in enumerate(cells[0])]
    data = [(list(r) + [''] * len(cols))[:len(cols)] for r in cells[1:]]
    if not is_valid(cols, data):
        return None
    acc, confs = get_confidence(cols, data)
    return Table(0, page_num, page_num, None, cols, data,
                 BBox(rx, ry, rx+rw, ry+rh, page_num), "ocr_grid", acc, confs)


class OcrExtractor:
    def __init__(self, lang=OCR_LANG):
        self.lang = lang
        self.pymupdf_ok = _has_pymupdf()
        if not self.pymupdf_ok:
            log.warning("pymupdf not installed - run: pip install pymupdf")
        # easyocr is lazy-loaded on first use to avoid slow startup

    @property
    def ok(self):
        return self.pymupdf_ok

    def extract(self, pdf_path, page_num):
        # OCR a full page (scanned/image-only pages)
        if not self.ok:
            return []
        try:
            img = _pdf_page_to_image(pdf_path, page_num)
        except Exception as e:
            log.error("page render failed page %d: %s", page_num, e)
            return []
        binary = preprocess(img)
        tables = []
        for region in find_table_regions(img):
            t = _extract_grid(binary, img, region, page_num, self.lang)
            if t:
                tables.append(t)
        if not tables:
            # no bordered regions found — OCR whole page and cluster words
            words = _ocr_words(img, self.lang)
            t = _words_to_table(words, page_num)
            if t:
                tables.append(t)
        log.debug("page %d: %d table(s) via OCR", page_num, len(tables))
        return tables

    def extract_page_images(self, pdf_path, page, page_num):
        # OCR tables inside embedded images on a text page (mixed pages)
        if not self.ok:
            return []
        big_images = [
            img for img in page.images
            if (img['x1'] - img['x0']) > 100 and (img['bottom'] - img['top']) > 80
        ]
        if not big_images:
            return []
        try:
            full_img = _pdf_page_to_image(pdf_path, page_num)
        except Exception as e:
            log.error("render failed page %d: %s", page_num, e)
            return []
        scale_x = full_img.shape[1] / float(page.width)
        scale_y = full_img.shape[0] / float(page.height)
        tables = []
        for img_obj in big_images:
            px0 = max(0, int(img_obj['x0'] * scale_x))
            py0 = max(0, int(img_obj['top'] * scale_y))
            px1 = min(full_img.shape[1], int(img_obj['x1'] * scale_x))
            py1 = min(full_img.shape[0], int(img_obj['bottom'] * scale_y))
            crop = full_img[py0:py1, px0:px1]
            if crop.size == 0:
                continue
            binary = preprocess(crop)
            region = (0, 0, crop.shape[1], crop.shape[0])
            t = _extract_grid(binary, crop, region, page_num, self.lang)
            if t:
                tables.append(t)
            else:
                words = _ocr_words(crop, self.lang)
                t = _words_to_table(words, page_num)
                if t:
                    tables.append(t)
        log.debug("page %d: %d table(s) from embedded images", page_num, len(tables))
        return tables
