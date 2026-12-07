"""Find the sheet of paper in a phone photo and cut away what is around it.

A camera does not record a page's size the way a scanner does, and a photo usually shows
some of the table, rack or floor around the paper. Left in, that background is read as
letters and the page size and margins come out wrong. The paper is found like this, on a
small copy of the photo:

1. Small print and thin bright patterns are wiped out with a light grayscale closing and
   opening, so the paper becomes smooth while a textured background (a wire rack, wood)
   stays textured.
2. The smooth areas are flood-filled from bright points spread over the photo. Neighbouring
   pixels may differ only a little, so a fill follows gentle shading across the paper but
   stops at the sharp step to the background. Large fills about as bright as the biggest
   one are paper; together they make the page even when a dark bar runs right across it.
3. Paper has straight edges, so a straight line is fitted along each side of the paper
   area: the outermost line that many points of that side lie on. Dark print at the edge
   of the paper (a heading bar) only pushes points inward, so it cannot pull the line into
   the page. A side whose line lies inside the photo has background beyond it; otherwise
   the paper runs off that side of the photo.

When both the top and bottom edges (or both the left and right edges) are in the photo,
the page is flattened to a rectangle: those edges become straight and level, which undoes
the slant of a photo taken at an angle. Where the paper runs off the photo, the photo's own
edge stands in for the paper's. Otherwise the photo is cut to the rows and columns that are
mostly paper, and what is left of the background is painted white.

Nothing is cut when no clear background is found, so photos that show only the paper, and
scans, keep their size.

Photos are also lit unevenly (a shadow across one corner), which makes the shaded paper look
like ink to a single black-and-white threshold. :func:`even_light` brightens each part of
the page by how dark its paper is, so the paper is white all over, as on a scan; ruled-line
detection uses it.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

WORK_SIDE = 800           # px; long side of the copy the paper is looked for on
SMOOTH_SHARE = 1 / 60     # smoothing kernel, as a share of the copy's short side
MIN_PAPER_SHARE = 0.2     # the paper covers at least this much of the photo
MAX_PAPER_SHARE = 0.97    # more than this: the photo shows only paper
FILL_STEPS = (2, 3, 4)    # flood-fill tolerances; paper must come out about the same with each
MAX_FILL_SPREAD = 0.05    # share of the photo by which those fills may differ
SEED_GRID = 7             # seeds per row and column, over the middle 80% of the photo
MIN_PIECE = 0.02          # a fill smaller than this share of the photo is not paper
PIECE_BRIGHTNESS = 0.7    # a piece of paper is at least this bright, relative to the biggest
MIN_CUT = 0.01            # a side counts as background only when this much is cut off
EDGE_TRIM = 0.004         # share of the page painted white along each real paper edge: the
                          # fitted edge can be a few pixels out, and nothing is printed there
EDGE_BAND = 0.025         # ...and how far in a shadow along the paper's edge is looked for
EDGE_SHADOW = 0.5         # rows (or columns) of the band this dark are the edge's shadow
CORNER_MARGIN = 0.02      # corners may lie this far outside the photo (share of its size)
MIN_INLIERS = 0.3         # share of an edge's samples that must lie on its straight line
MAX_OUTSIDE = 0.2         # share that may lie beyond it (small leaks into the background)
LINE_TOLERANCE = 3.0      # px of the small copy; points this close are on the line
LINE_SAMPLES = 40         # points per edge used to propose lines
PAPERS = ((8.27, 11.69), (8.5, 11.0), (8.5, 13.0), (8.5, 14.0))  # A4, Letter, Folio, Legal
LIGHT_STEP = 8            # the paper's brightness is measured on a copy this many times smaller
LIGHT_WINDOW = 0.1        # ...over this share of the page's short side
UNEVEN_LIGHT = 0.15       # paper brightness varying more than this share is evened out


@dataclass
class Paper:
    """Where the paper is in a photo, in full-size pixels."""

    box: tuple[int, int, int, int]  # (x, y, w, h) of the rows and columns that are mostly paper
    mask: np.ndarray                 # uint8, 255 on the paper, same size as the photo
    corners: np.ndarray | None       # 4x2 float32, top-left, top-right, bottom-right,
                                     # bottom-left, of the area to flatten (see module doc)
    sides: tuple[str, ...] = ()      # the paper edges found ("top", "bottom", "left", "right")


def _smooth_paper(small: np.ndarray) -> np.ndarray:
    """The photo with print and thin bright patterns wiped out, so paper is one even area."""
    k = max(5, round(min(small.shape) * SMOOTH_SHARE) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    out = cv2.morphologyEx(small, cv2.MORPH_CLOSE, kernel)  # dark print
    out = cv2.morphologyEx(out, cv2.MORPH_OPEN, kernel)     # bright wires and specks
    return cv2.medianBlur(out, 5)


def _fill(clean: np.ndarray, seed: tuple[int, int], step: int) -> np.ndarray:
    h, w = clean.shape
    mask = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(clean.copy(), mask, seed, 255, loDiff=step, upDiff=step,
                  flags=4 | cv2.FLOODFILL_MASK_ONLY | (255 << 8))
    return mask[1:-1, 1:-1] > 0


def _paper_area(clean: np.ndarray) -> np.ndarray | None:
    """True on every large, smooth, bright area (the paper), or None when none is clear."""
    h, w = clean.shape
    found = np.zeros((h, w), bool)
    pieces: list[tuple[np.ndarray, float]] = []
    bright = float(np.percentile(clean, 60))
    for fy in np.linspace(0.1, 0.9, SEED_GRID):
        for fx in np.linspace(0.1, 0.9, SEED_GRID):
            x, y = round(fx * (w - 1)), round(fy * (h - 1))
            if found[y, x] or clean[y, x] < bright:
                continue
            fills = [_fill(clean, (x, y), step) for step in FILL_STEPS]
            found |= fills[-1]
            shares = [float(f.mean()) for f in fills]
            if shares[1] < MIN_PIECE or shares[-1] - shares[0] > MAX_FILL_SPREAD:
                continue  # a speck of background, or a fill that leaks out of the paper
            pieces.append((fills[1], float(np.median(clean[fills[1]]))))
    if not pieces:
        return None
    biggest = max(pieces, key=lambda piece: int(piece[0].sum()))
    area = np.zeros((h, w), bool)
    for piece, level in pieces:
        if level >= PIECE_BRIGHTNESS * biggest[1]:
            area |= piece
    return area


Line = tuple[float, float]  # position = slope * along + offset, in pixels of the small copy


def _fit_line(along: np.ndarray, position: np.ndarray, outward: int) -> Line | None:
    """The outermost straight line that many of the points lie on.

    ``outward`` is -1 when the background is at lower positions (top and left edges) and
    +1 when it is at higher ones. Lines are proposed through pairs of points; a line with
    more than MAX_OUTSIDE of the points beyond it is inside the paper and is not used.
    """
    count = len(along)
    if count < 10:
        return None
    picks = np.unique(np.linspace(0, count - 1, min(LINE_SAMPLES, count)).round().astype(int))
    best: tuple[int, np.ndarray] | None = None
    for i, a in enumerate(picks):
        for b in picks[i + 1:]:
            if along[b] == along[a]:
                continue
            slope = (position[b] - position[a]) / (along[b] - along[a])
            offset = position[a] - slope * along[a]
            residual = (position - (slope * along + offset)) * outward
            inliers = np.abs(residual) <= LINE_TOLERANCE
            if (residual > LINE_TOLERANCE).mean() > MAX_OUTSIDE:
                continue
            if best is None or int(inliers.sum()) > best[0]:
                best = (int(inliers.sum()), inliers)
    if best is None or best[0] < MIN_INLIERS * count:
        return None
    slope, offset = np.polyfit(along[best[1]], position[best[1]], 1)
    return float(slope), float(offset)


def _edges(mask: np.ndarray) -> dict[str, Line | None]:
    """Fitted lines for the top, bottom, left and right edges of the paper area (bool mask).

    Top and bottom lines give y from x; left and right lines give x from y.
    """
    h, w = mask.shape
    filled = mask
    out: dict[str, Line | None] = {}
    for name, grid, length in (("top", filled, h), ("left", filled.T, w)):
        has = grid.any(axis=0)
        along = np.nonzero(has)[0].astype(float)
        first = grid.argmax(axis=0)[has].astype(float)
        last = (length - 1 - grid[::-1].argmax(axis=0))[has].astype(float)
        out[name] = _fit_line(along, first, -1)
        out["bottom" if name == "top" else "right"] = _fit_line(along, last, 1)
    return out


def _inside(line: Line | None, span: int, length: int, start: bool) -> bool:
    """True when some of the line lies inside the photo, with background beyond it."""
    if line is None:
        return False
    ends = (line[1], line[0] * (span - 1) + line[1])
    if start:
        return max(ends) >= MIN_CUT * length
    return min(ends) <= (1 - MIN_CUT) * length - 1


def _paper_mask(shape: tuple[int, int], edges: dict[str, Line | None]) -> np.ndarray:
    """255 inside every edge that has background beyond it."""
    h, w = shape
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    inside = np.ones((h, w), bool)
    for name, line in edges.items():
        if line is None:
            continue
        slope, offset = line
        if name == "top":
            inside &= ys >= slope * xs + offset
        elif name == "bottom":
            inside &= ys <= slope * xs + offset
        elif name == "left":
            inside &= xs >= slope * ys + offset
        else:
            inside &= xs <= slope * ys + offset
    return np.where(inside, 255, 0).astype(np.uint8)


def _corners(edges: dict[str, Line | None], width: int, height: int) -> np.ndarray | None:
    """Top-left, top-right, bottom-right, bottom-left corners of the area to flatten.

    Needs a pair of opposite paper edges (top and bottom, or left and right); the photo's
    own edges stand in for paper edges that are not in the photo.
    """
    if not ((edges["top"] and edges["bottom"]) or (edges["left"] and edges["right"])):
        return None
    lines = {"top": edges["top"] or (0.0, 0.0),
             "bottom": edges["bottom"] or (0.0, height - 1.0),
             "left": edges["left"] or (0.0, 0.0),
             "right": edges["right"] or (0.0, width - 1.0)}
    mx, my = CORNER_MARGIN * width, CORNER_MARGIN * height
    points = []
    for horizontal, vertical in (("top", "left"), ("top", "right"), ("bottom", "right"),
                                 ("bottom", "left")):
        a, b = lines[horizontal]  # y = a x + b
        c, d = lines[vertical]    # x = c y + d
        if abs(1 - a * c) < 1e-6:
            return None
        y = (a * d + b) / (1 - a * c)
        x = c * y + d
        if not (-mx <= x <= width - 1 + mx and -my <= y <= height - 1 + my):
            return None  # a corner of the paper is cut off by the photo's edge
        points.append((x, y))
    return np.array(points, dtype=np.float32)


def find_paper(gray: np.ndarray) -> Paper | None:
    """The paper in a photo, or None when the photo shows no clear background around it."""
    height, width = gray.shape[:2]
    scale = WORK_SIDE / max(height, width)
    if scale >= 1:
        return None  # too small to be a photo worth cutting
    small = cv2.resize(gray, (max(1, round(width * scale)), max(1, round(height * scale))),
                       interpolation=cv2.INTER_AREA)
    area = _paper_area(_smooth_paper(small))
    if area is None:
        return None
    sh, sw = small.shape
    edges = _edges(area)
    edges = {name: line if _inside(line, sw if name in ("top", "bottom") else sh,
                                   sh if name in ("top", "bottom") else sw,
                                   name in ("top", "left")) else None
             for name, line in edges.items()}
    if not any(edges.values()):
        return None  # the paper runs off every side: nothing to cut away
    mask_small = _paper_mask((sh, sw), edges)
    share = float((mask_small > 0).mean())
    if not MIN_PAPER_SHARE <= share <= MAX_PAPER_SHARE:
        return None
    rows = np.nonzero((mask_small > 0).mean(axis=1) > 0.5)[0]
    cols = np.nonzero((mask_small > 0).mean(axis=0) > 0.5)[0]
    if not len(rows) or not len(cols):
        return None
    corners = _corners(edges, sw, sh)
    x0, y0 = round(cols[0] / sw * width), round(rows[0] / sh * height)
    x1, y1 = round((cols[-1] + 1) / sw * width), round((rows[-1] + 1) / sh * height)
    mask = cv2.resize(mask_small, (width, height), interpolation=cv2.INTER_LINEAR)
    mask = np.where(mask >= 128, 255, 0).astype(np.uint8)
    return Paper(box=(x0, y0, x1 - x0, y1 - y0), mask=mask,
                 corners=None if corners is None else corners / scale,
                 sides=tuple(name for name, line in edges.items() if line is not None))


def flatten(image: np.ndarray, paper: Paper) -> np.ndarray:
    """The page alone: perspective-corrected when its corners are known, else cut out."""
    white = (255,) * image.shape[2] if image.ndim == 3 else 255
    if paper.corners is not None:
        tl, tr, br, bl = paper.corners
        w = round(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
        h = round(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
        target = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
        matrix = cv2.getPerspectiveTransform(paper.corners, target)
        out = cv2.warpPerspective(image, matrix, (w, h), flags=cv2.INTER_CUBIC,
                                  borderMode=cv2.BORDER_CONSTANT, borderValue=white)
        for side in paper.sides:
            _clear_edge(out, side, white)
        return out
    x, y, w, h = paper.box
    out = image[y:y + h, x:x + w].copy()
    # a little paper is given up rather than leave a dark rim of background
    grow = max(3, min(w, h) // 150) | 1
    outside = cv2.dilate(255 - paper.mask[y:y + h, x:x + w], np.ones((grow, grow), np.uint8))
    out[outside > 0] = white
    return out


def _clear_edge(page: np.ndarray, side: str, white: int | tuple[int, ...]) -> None:
    """Paint white the strip along one paper edge, and the edge's shadow line, in place."""
    turned = {"top": page, "bottom": page[::-1], "left": page.swapaxes(0, 1),
              "right": page.swapaxes(0, 1)[::-1]}[side]  # views: the edge is at row 0
    length = max(page.shape[:2])
    depth = max(2, round(EDGE_TRIM * length))
    band = turned[:max(depth + 1, round(EDGE_BAND * length))]
    gray = band if band.ndim == 2 else band.mean(axis=2)
    paper = float(np.median(gray[depth:])) if gray.shape[0] > depth else 255.0
    shadow = np.nonzero((gray < 0.75 * paper).mean(axis=1) > EDGE_SHADOW)[0]
    if len(shadow):
        depth = max(depth, int(shadow[-1]) + 3)
    turned[:depth] = white


def estimate_dpi(width: int, height: int) -> int:
    """Resolution at which a page of that many pixels is the standard paper of nearest shape."""
    short, long_ = sorted((max(1, width), max(1, height)))
    aspect = long_ / short
    paper_short, _ = min(PAPERS, key=lambda p: abs(p[1] / p[0] - aspect))
    return int(min(1200, max(50, round(short / paper_short))))


def even_light(image: np.ndarray) -> np.ndarray | None:
    """The page with its paper made evenly white, or None when the light is already even."""
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    small = cv2.resize(gray, (max(1, w // LIGHT_STEP), max(1, h // LIGHT_STEP)),
                       interpolation=cv2.INTER_AREA)
    k = max(3, round(min(small.shape) * LIGHT_WINDOW) | 1)
    paper = cv2.dilate(small, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    paper = cv2.blur(paper, (k, k)).astype(np.float32)
    low, high = np.percentile(paper, (5, 95))
    if low >= (1 - UNEVEN_LIGHT) * high:
        return None
    gain = 255.0 / np.maximum(cv2.resize(paper, (w, h), interpolation=cv2.INTER_LINEAR), 1.0)
    if image.ndim == 3:
        gain = gain[..., None]
    return np.clip(image.astype(np.float32) * gain, 0, 255).astype(np.uint8)
