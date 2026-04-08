import logging
from pathlib import Path
import pdfplumber
from extractors.base import DocResult
from extractors.digital import extract_digital
from extractors.ocr import OcrExtractor
from utils.analyzer import is_scanned
from utils.merger import merge_tables

log = logging.getLogger(__name__)


def run(pdf_path, force_ocr=False, ocr_lang="eng"):
    doc_id = Path(pdf_path).stem
    ocr = OcrExtractor(lang=ocr_lang)
    all_tables = []
    counter = 1
    with pdfplumber.open(str(pdf_path)) as pdf:
        log.info("%d page(s) in %s", len(pdf.pages), Path(pdf_path).name)
        for i, page in enumerate(pdf.pages, start=1):
            if force_ocr or is_scanned(page):
                # page has no readable text — treat as a scanned image
                log.info("page %d -> OCR (scanned)", i)
                tables = ocr.extract(pdf_path, i)
            else:
                # page has text — extract digitally
                log.info("page %d -> digital", i)
                tables = extract_digital(page, i)
                # also check if the page has embedded images (mixed page)
                if page.images and ocr.ok:
                    img_tables = ocr.extract_page_images(pdf_path, page, i)
                    if img_tables:
                        log.info("page %d -> %d extra table(s) from embedded images", i, len(img_tables))
                        tables += img_tables
            for t in tables:
                t.table_id = counter
                counter += 1
            all_tables.extend(tables)
    merged = merge_tables(all_tables)
    for idx, t in enumerate(merged, start=1):
        t.table_id = idx
    log.info("%d table(s) extracted from %s", len(merged), Path(pdf_path).name)
    return DocResult(doc_id=doc_id, tables=merged)
