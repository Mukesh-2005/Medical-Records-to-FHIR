"""Stage 2: find tick boxes on a scanned page and decide whether each is ticked. Looks only at the picture of the page, so it does not depend on
what the form says or where the boxes are. A box = a small, roughly square outline with all four sides; ticked = ink inside it."""
import numpy as np, cv2, pymupdf

DPI = 200


def page_image(path, page_no):
    """Grey picture of one page (1-based) of a scanned PDF."""
    doc = pymupdf.open(path); pm = doc[page_no - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY); doc.close()
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width).copy()


def find_boxes(grey):
    """Returns dicts x, y, w, h (pixels at DPI), fill (share of ink in the middle), ticked, sure."""
    H, W = grey.shape; side = 9 / 612 * W                               # an ordinary 9 point box on a letter page
    paper = float(np.median(grey))
    found = []
    for level in (0.80, 0.90):                                          # a second, more sensitive pass picks up faint outlines
        ink = (grey < paper * level).astype(np.uint8)
        ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
        n, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
        for x, y, w, h, area in stats[1:]:
            if not (0.95 * side <= w <= 1.5 * side and 0.95 * side <= h <= 1.5 * side and 0.82 <= w / h <= 1.22): continue
            c = ink[y:y + h, x:x + w]; b = max(int(0.2 * min(w, h)), 3)
            left = c[:, :b].any(axis=1).mean(); right = c[:, -b - 2:].any(axis=1).mean(); top = c[:b + 2, :].any(axis=0).mean(); bottom = c[-b:, :].any(axis=0).mean()
            straight = min(max(c[:, i].mean() for i in range(b)), max(c[-1 - i, :].mean() for i in range(b)),      # each side of a drawn box is a straight stroke; letters are not
                           max(c[i, :].mean() for i in range(b + 2)), max(c[:, -1 - i].mean() for i in range(b + 3)))
            if not (left >= 0.8 and bottom >= 0.8 and right >= 0.55 and top >= 0.55 and straight >= 0.75): continue
            if any(abs(x - o['x']) < side / 2 and abs(y - o['y']) < side / 2 for o in found): continue
            m = int(0.24 * min(w, h)); middle = c[m:h - m, m:w - m]; fill = float(middle.mean()) if middle.size else 0.0
            if fill > 0.58: continue                                       # a solid blot, not a box
            beside = [ink[y:y + h, max(x - 8, 0):max(x - 3, 0)], ink[y:y + h, x + w + 3:x + w + 7]]
            if any(s.size and s.mean() > 0.12 for s in beside): continue    # a letter inside a word has neighbours; a tick box stands alone
            found.append(dict(x=int(x), y=int(y), w=int(w), h=int(h), fill=round(fill, 3), ticked=fill >= 0.16, sure=fill >= 0.25 or fill <= 0.05))
    return sorted(found, key=lambda o: (o['y'], o['x']))


def same_size(boxes):
    """The tick boxes of one form share a size. Drop outlines that do not match the size of the empty ones (stray letters, blots)."""
    empty = [b for b in boxes if b['fill'] <= 0.03]
    if len(empty) < 3: return boxes
    w, h = np.median([b['w'] for b in empty]), np.median([b['h'] for b in empty])
    return [b for b in boxes if -0.17 * w <= b['w'] - w <= (0.26 if b['ticked'] else 0.17) * w and -0.17 * h <= b['h'] - h <= (0.26 if b['ticked'] else 0.17) * h]      # a tick may stick out of its box
