import cv2
import numpy as np


def to_gray(img):
    if len(img.shape) == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    return img


def binarize(gray):
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)


def denoise(img):
    if len(img.shape) == 3:
        return cv2.fastNlMeansDenoisingColored(img, None, 10, 10, 7, 21)
    return cv2.fastNlMeansDenoising(img, None, 10, 7, 21)


def deskew(img):
    # rotate image to fix scan skew
    gray = to_gray(img)
    if np.mean(gray) > 127:
        gray = 255 - gray
    coords = np.column_stack(np.where(gray > 0))
    if len(coords) < 10:
        return img
    angle = cv2.minAreaRect(coords)[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    if abs(angle) < 0.1:
        return img
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def preprocess(img):
    # full preprocessing pipeline for OCR
    img = deskew(img)
    img = denoise(img)
    return binarize(to_gray(img))


def find_table_regions(img):
    # detect bordered table regions using line morphology
    gray = to_gray(img)
    h, w = gray.shape
    _, thresh = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY_INV)

    h_kern = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 30), 1))
    h_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_kern, iterations=2)

    v_kern = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, h // 30)))
    v_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, v_kern, iterations=2)

    combined = cv2.add(h_lines, v_lines)
    dk = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
    combined = cv2.dilate(combined, dk, iterations=3)

    contours, _ = cv2.findContours(combined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = w * h * 0.01
    regions = []
    for cnt in contours:
        rx, ry, rw, rh = cv2.boundingRect(cnt)
        if rw * rh >= min_area and rw > 50 and rh > 30:
            regions.append((rx, ry, rw, rh))
    return regions
