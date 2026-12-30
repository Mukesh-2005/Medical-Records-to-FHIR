"""Ruled table lines are erased from a scanned page's picture before it is read (for extractor/ruled_rows.py; docs/phase4_ruled_lines_design.md).

Signal: the shape of the ink only. Straight runs longer than any letter that touch each other and form a grid are table borders, in any hospital's
table. A page without a grid is not read again, so its text is exactly what it was. All lengths are pixels of the enlarged picture (300 dpi)."""
import cv2
import numpy as np

H_LINE, V_LINE = 80, 60            # a straight run at least this long is part of a line
THIN, DOT, GAP = 8, 24, 16         # dots, dashes and broken pieces no thicker than THIN (vertical ones no longer than DOT) join across GAP
MIN_WIDTH, MIN_ACROSS, MIN_DOWN = 0.25, 3, 2       # a grid: a quarter of the page wide, 3 horizontal and 2 vertical lines crossing


def _long_runs(ink, down):
    """The pixels of `ink` that lie on a straight run: horizontal, or vertical with down=True. Dotted and broken lines are joined first."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    width, height = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]
    thin = (width <= THIN) & (height <= DOT) if down else height <= THIN
    thin[0] = False                                                                   # label 0 is the paper
    pieces = thin[labels].astype(np.uint8) * 255
    shape = lambda length: np.ones((length, 1) if down else (1, length), np.uint8)
    joined = cv2.morphologyEx(pieces, cv2.MORPH_CLOSE, shape(GAP + 1))
    run = shape(V_LINE if down else H_LINE)
    return cv2.morphologyEx(ink, cv2.MORPH_OPEN, run) | cv2.morphologyEx(joined, cv2.MORPH_OPEN, run)


def _most_crossed(mask, axis):
    """The largest number of separate lines met along one column (axis=0) or one row (axis=1)."""
    on = mask > 0
    starts = np.diff(on.astype(np.int8), axis=axis, prepend=0) == 1
    return int(starts.sum(axis=axis).max()) if on.any() else 0


def grid_mask(grey):
    """-> a boolean picture of the lines of every ruled grid, or None when the page has none."""
    ink = cv2.adaptiveThreshold(grey, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 10)
    across, down = _long_runs(ink, False), _long_runs(ink, True)
    lines = cv2.dilate(across | down, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(lines, connectivity=8)
    found = np.zeros(grey.shape, bool)
    for i in range(1, count):
        x, y, w, h = stats[i, :4]
        if w < MIN_WIDTH * grey.shape[1]:
            continue
        here = labels[y:y + h, x:x + w] == i
        if _most_crossed(across[y:y + h, x:x + w] * here, 0) >= MIN_ACROSS and _most_crossed(down[y:y + h, x:x + w] * here, 1) >= MIN_DOWN:
            found[y:y + h, x:x + w] |= here
    return found if found.any() else None


def erase(grey):
    """-> the picture with the grid lines set to white, or None when the page has no grid."""
    found = grid_mask(grey)
    if found is None:
        return None
    out = grey.copy()
    out[found] = 255
    return out


def boxes(found):
    """[(left, top, right, bottom)] round each grid of a grid_mask."""
    count, _, stats, _ = cv2.connectedComponentsWithStats(found.astype(np.uint8), connectivity=8)
    return [(int(x), int(y), int(x + w), int(y + h)) for x, y, w, h in (stats[i, :4] for i in range(1, count))]


def reread(pdf, page_no):
    """-> (OCR words of the page read without its grid lines, error or None, the box round each grid); (None, None, []) when the page has no grid."""
    from PIL import Image
    from stage1_ocr_all import page_picture, read_picture                      # the pipeline's own render and engine (tools/)
    grey = np.asarray(page_picture(pdf, page_no - 1))
    found = grid_mask(grey)
    if found is None:
        return None, None, []
    clean = grey.copy()
    clean[found] = 255
    return read_picture(Image.fromarray(clean)) + (boxes(found),)
