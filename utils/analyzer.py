import logging
import pdfplumber
from config import SCANNED_PAGE_TEXT_THRESHOLD, SCANNED_PAGE_WORD_THRESHOLD

log = logging.getLogger(__name__)


def is_scanned(page):
    # check if page has enough text to extract digitally
    try:
        text = page.extract_text() or ""
        words = page.extract_words()
        if len(text.strip()) < SCANNED_PAGE_TEXT_THRESHOLD or len(words) < SCANNED_PAGE_WORD_THRESHOLD:
            log.debug("page looks scanned (%d chars, %d words)", len(text.strip()), len(words))
            return True
        return False
    except Exception as e:
        log.warning("could not read page text: %s", e)
        return False
