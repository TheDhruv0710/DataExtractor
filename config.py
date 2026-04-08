# page classification thresholds
SCANNED_PAGE_TEXT_THRESHOLD = 50
SCANNED_PAGE_WORD_THRESHOLD = 10

# pdfplumber table settings - three strategies tried in order
PDF_LINES = {
    "vertical_strategy": "lines",
    "horizontal_strategy": "lines",
    "snap_tolerance": 3,
    "join_tolerance": 3,
    "edge_min_length": 3,
    "min_words_vertical": 3,
    "min_words_horizontal": 1,
    "intersection_tolerance": 3,
    "text_tolerance": 3,
}

PDF_LINES_STRICT = {
    "vertical_strategy": "lines_strict",
    "horizontal_strategy": "lines_strict",
    "snap_tolerance": 3,
    "join_tolerance": 3,
    "edge_min_length": 3,
    "min_words_vertical": 3,
    "min_words_horizontal": 1,
    "intersection_tolerance": 3,
    "text_tolerance": 3,
}

# minimum table size to be considered valid
MIN_ROWS = 2
MIN_COLS = 2
MIN_FILL = 0.25

# OCR settings
OCR_DPI = 300
OCR_LANG = "en"  # easyocr uses 'en' not 'eng'

# multi-page merge thresholds
MERGE_COL_TOL = 0
MERGE_SIM = 0.70
