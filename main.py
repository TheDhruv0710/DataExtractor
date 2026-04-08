import argparse
import logging
import sys
import time
from pathlib import Path

from extractors.pipeline import run
from exporters.json_exp import save_json
from exporters.csv_exp import save_csv


def setup_log(verbose, log_file=None):
    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)-8s] %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
    )
    if not verbose:
        for name in ("pdfminer", "PIL", "camelot"):
            logging.getLogger(name).setLevel(logging.WARNING)


def get_args():
    p = argparse.ArgumentParser(description="Extract tables from PDFs into JSON/CSV/Excel")
    p.add_argument("--input", "-i", required=True, help="Input folder or single PDF file")
    p.add_argument("--output", "-o", required=True, help="Output folder")
    p.add_argument("--format", "-f", choices=["json", "csv", "both"], default="both")
    p.add_argument("--ocr-force", action="store_true", help="Force OCR on every page")
    p.add_argument("--ocr-lang", default="eng", help="Tesseract language, e.g. eng")
    p.add_argument("--log-file", help="Optional log file path")
    p.add_argument("--verbose", "-v", action="store_true")
    return p.parse_args()


def main():
    args = get_args()
    setup_log(args.verbose, args.log_file)
    log = logging.getLogger("main")

    inp = Path(args.input)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    if inp.is_file() and inp.suffix.lower() == ".pdf":
        files = [inp]
    elif inp.is_dir():
        files = sorted(inp.glob("*.pdf"))
    else:
        log.error("--input must be a PDF file or folder: %s", inp)
        return 1

    if not files:
        log.warning("no PDF files found in %s", inp)
        return 0

    log.info("found %d PDF(s)", len(files))
    total = 0
    failed = []

    for i, pdf in enumerate(files, start=1):
        print(f"[{i}/{len(files)}] {pdf.name}")
        log.info("--- %s ---", pdf.name)
        t0 = time.perf_counter()
        try:
            result = run(pdf, force_ocr=args.ocr_force, ocr_lang=args.ocr_lang)
            elapsed = time.perf_counter() - t0
            total += len(result.tables)
            log.info("%d table(s) in %.1fs", len(result.tables), elapsed)

            doc_out = out / result.doc_id
            doc_out.mkdir(exist_ok=True)

            if args.format in ("json", "both"):
                save_json(result, doc_out)
            if args.format in ("csv", "both"):
                save_csv(result, doc_out)
        except Exception as e:
            log.error("failed %s: %s", pdf.name, e, exc_info=args.verbose)
            failed.append(pdf.name)

    log.info("done — %d file(s), %d table(s), %d failed", len(files), total, len(failed))
    for f in failed:
        log.warning("  x %s", f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
