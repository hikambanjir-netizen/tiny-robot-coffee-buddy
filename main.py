#!/usr/bin/env python3
"""Tiny Robot Coffee Buddy - a cozy indie-game icon, drawn in pure stdlib.

Renders one square PNG (1024x1024) of the cutest tiny robot buddy holding
a cup of coffee, and writes it to $MAKEFUN_OUTPUT_DIR/entry.png
(default /output). No third-party packages: a minimal PNG encoder
(zlib + struct) and a small span-based vector rasterizer.
"""
import binascii
import math
import os
import struct
import sys
import zlib

W = H = 1024

# ---------------------------------------------------------------- palette
CREAM = (255, 249, 240)      # robot head / belly
CREAM_DK = (246, 232, 210)
TEAL = (143, 207, 192)       # robot body
TEAL_DK = (94, 164, 148)
OUTLINE = (90, 70, 54)       # warm dark brown outlines
EYE = (51, 38, 30)
BLUSH = (244, 158, 140)
CORAL = (232, 106, 90)
MUSTARD = (240, 178, 62)     # coffee cup
MUSTARD_DK = (214, 146, 32)
COFFEE = (74, 46, 31)
COFFEE_LT = (107, 66, 38)
SLEEVE = (255, 243, 220)
BG_TOP = (255, 248, 236)
BG_BOT = (255, 223, 172)
WHITE = (255, 255, 255)
SHADOW = (176, 122, 69)


def mix(c1, c2, t):
    return tuple(int(round(a + (b - a) * t)) for a, b in zip(c1, c2))


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.rows = [bytearray(w * 3) for _ in range(h)]

    def span(self, y, x0, x1, rgb, a=1.0):
        """Fill row y from float x0 to x1 with antialiased edges."""
        if y < 0 or y >= self.h or x1 <= x0:
            return
        x0 = max(x0, 0.0)
        x1 = min(x1, float(self.w))
        if x1 <= x0:
            return
        row = self.rows[y]
        i0 = int(math.floor(x0))
        i1 = int(math.floor(x1))
        if a >= 1.0:
            # interior: solid slice fill
            lo = i0 + (1 if x0 > i0 else 0)
            hi = i1
            if lo < hi:
                row[lo * 3:hi * 3] = bytes(rgb) * (hi - lo)
            # left edge pixel
            if x0 > i0:
                cov = 1.0 - (x0 - i0)
                self._blend_px(row, i0, rgb, cov)
            # right edge pixel (only when it is a distinct partial pixel)
            if x1 > i1 and i1 != i0:
                self._blend_px(row, i1, rgb, x1 - i1)
            elif x1 > i1 and i1 == i0:
                # whole span inside one pixel
                self._blend_px(row, i0, rgb, x1 - x0)
        else:
            for i in range(i0, i1 + 1):
                cov = min(x1, i + 1.0) - max(x0, float(i))
                if cov > 0:
                    self._blend_px(row, i, rgb, a * cov)

    @staticmethod
    def _blend_px(row, i, rgb, a):
        if a <= 0:
            return
        j = i * 3
        if a >= 1.0:
            row[j], row[j + 1], row[j + 2] = rgb
            return
        inv = 1.0 - a
        row[j] = int(round(row[j] * inv + rgb[0] * a))
        row[j + 1] = int(round(row[j + 1] * inv + rgb[1] * a))
        row[j + 2] = int(round(row[j + 2] * inv + rgb[2] * a))

    def vgrad(self, top, bot):
        for y in range(self.h):
            c = mix(top, bot, y / (self.h - 1))
            self.rows[y][:] = bytes(c) * self.w

    def disc(self, cx, cy, r, rgb, a=1.0):
        y0 = max(0, int(math.floor(cy - r)))
        y1 = min(self.h - 1, int(math.ceil(cy + r)))
        for y in range(y0, y1 + 1):
            dy = (y + 0.5) - cy
            d2 = r * r - dy * dy
            if d2 <= 0:
                continue
            dx = math.sqrt(d2)
            # soften the top/bottom rows of the disc
            edge = r - abs(dy)
            ay = a if edge >= 1.0 else a * max(0.0, min(1.0, edge + 0.5))
            self.span(y, cx - dx, cx + dx, rgb, ay)

    def ellipse(self, cx, cy, rx, ry, rgb, a=1.0):
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.h - 1, int(math.ceil(cy + ry)))
        for y in range(y0, y1 + 1):
            dy = ((y + 0.5) - cy) / ry
            d2 = 1.0 - dy * dy
            if d2 <= 0:
                continue
            dx = rx * math.sqrt(d2)
            edge = ry * (1.0 - abs(dy))
            ay = a if edge >= 1.0 else a * max(0.0, min(1.0, edge + 0.5))
            self.span(y, cx - dx, cx + dx, rgb, ay)

    def rrect(self, x, y, w, h, r, rgb, a=1.0):
        y0 = max(0, int(math.floor(y)))
        y1 = min(self.h - 1, int(math.ceil(y + h)))
        for yy in range(y0, y1 + 1):
            yc = yy + 0.5
            if yc < y + r:
                dy = (y + r) - yc
                dx = math.sqrt(max(0.0, r * r - dy * dy))
                x0, x1 = x + r - dx, x + w - r + dx
            elif yc > y + h - r:
                dy = yc - (y + h - r)
                dx = math.sqrt(max(0.0, r * r - dy * dy))
                x0, x1 = x + r - dx, x + w - r + dx
            else:
                x0, x1 = x, x + w
            self.span(yy, x0, x1, rgb, a)

    def poly(self, pts, rgb, a=1.0):
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= yc < y2p) or (y2p <= yc < y1p):
                    t = (yc - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                self.span(y, xs[k], xs[k + 1], rgb, a)

    def thick_line(self, x1, y1, x2, y2, w, rgb, a=1.0, steps=None):
        """A capsule segment drawn as overlapping discs."""
        length = math.hypot(x2 - x1, y2 - y1)
        if steps is None:
            steps = max(2, int(length / (w * 0.4)) + 1)
        for i in range(steps + 1):
            t = i / steps
            self.disc(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, w / 2.0, rgb, a)

    def arc_discs(self, cx, cy, r, a0, a1, disc_r, rgb, a=1.0, steps=26):
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            self.disc(cx + r * math.cos(t), cy + r * math.sin(t), disc_r, rgb, a)

    def diamond(self, cx, cy, r, rgb, a=1.0):
        self.poly([(cx, cy - r), (cx + r * 0.45, cy), (cx, cy + r),
                   (cx - r * 0.45, cy)], rgb, a)

    def heart(self, cx, cy, s, rgb, a=1.0):
        """A small heart: two lobes + a triangle, s = half-width."""
        self.disc(cx - s * 0.52, cy - s * 0.28, s * 0.58, rgb, a)
        self.disc(cx + s * 0.52, cy - s * 0.28, s * 0.58, rgb, a)
        self.poly([(cx - s * 1.02, cy - s * 0.05), (cx + s * 1.02, cy - s * 0.05),
                   (cx, cy + s * 1.05)], rgb, a)


# ---------------------------------------------------------------- PNG out
def write_png(canvas, path):
    raw = bytearray()
    for row in canvas.rows:
        raw.append(0)  # filter: None
        raw += row
    data = zlib.compress(bytes(raw), 6)

    def chunk(typ, payload):
        c = struct.pack(">I", len(payload)) + typ + payload
        c += struct.pack(">I", binascii.crc32(typ + payload) & 0xFFFFFFFF)
        return c

    ihdr = struct.pack(">IIBBBBB", canvas.w, canvas.h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", data)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


# ---------------------------------------------------------------- scene
def draw(cv):
    # --- background: warm cream gradient + soft glow
    cv.vgrad(BG_TOP, BG_BOT)
    cv.disc(512, 500, 430, WHITE, 0.22)
    cv.disc(512, 500, 300, WHITE, 0.18)

    # --- sparkles and dots
    for (x, y, r, c) in [(180, 215, 16, (246, 168, 33)),
                          (852, 250, 13, CORAL),
                          (128, 600, 11, TEAL_DK),
                          (896, 640, 14, (246, 168, 33)),
                          (758, 148, 10, TEAL_DK),
                          (232, 830, 9, CORAL)]:
        cv.diamond(x, y, r, c, 0.85)
    for (x, y, r) in [(300, 150, 5), (700, 190, 4), (880, 430, 5),
                      (150, 420, 4), (820, 830, 5), (340, 900, 4)]:
        cv.disc(x, y, r, (214, 146, 32), 0.5)

    # --- soft ground shadow
    cv.ellipse(512, 884, 265, 34, SHADOW, 0.16)

    # --- feet
    cv.rrect(442, 782, 66, 48, 20, OUTLINE)
    cv.rrect(516, 782, 66, 48, 20, OUTLINE)
    cv.rrect(448, 788, 54, 36, 16, TEAL_DK)
    cv.rrect(522, 788, 54, 36, 16, TEAL_DK)

    # --- body (behind the cup)
    cv.rrect(392, 532, 248, 262, 62, OUTLINE)
    cv.rrect(400, 540, 232, 246, 56, TEAL)
    # belly panel with a tiny heart
    cv.rrect(448, 586, 136, 128, 42, CREAM)
    cv.heart(516, 656, 26, CORAL)
    # little chest light
    cv.disc(436, 590, 9, (255, 240, 170))
    cv.disc(436, 590, 4, WHITE)

    # --- right arm (viewer left): raised, holding the cup up
    cv.thick_line(414, 606, 330, 556, 36, OUTLINE)
    cv.thick_line(414, 606, 330, 556, 26, TEAL)
    cv.thick_line(330, 556, 268, 540, 36, OUTLINE)
    cv.thick_line(330, 556, 268, 540, 26, TEAL)

    # --- left arm (viewer right): waving hello
    cv.thick_line(618, 606, 676, 540, 36, OUTLINE)
    cv.thick_line(618, 606, 676, 540, 26, TEAL)
    cv.thick_line(676, 540, 700, 462, 36, OUTLINE)
    cv.thick_line(676, 540, 700, 462, 26, TEAL)
    # waving mitten + thumb
    cv.disc(704, 442, 24, OUTLINE)
    cv.disc(704, 442, 18, CREAM)
    cv.disc(724, 452, 10, OUTLINE)
    cv.disc(724, 452, 7, CREAM)

    # --- head
    # ears / side bolts
    cv.disc(348, 392, 26, OUTLINE)
    cv.disc(348, 392, 19, TEAL)
    cv.disc(348, 392, 7, CREAM)
    cv.disc(684, 392, 26, OUTLINE)
    cv.disc(684, 392, 19, TEAL)
    cv.disc(684, 392, 7, CREAM)
    # antenna
    cv.thick_line(516, 268, 516, 208, 12, OUTLINE)
    cv.disc(516, 196, 22, OUTLINE)
    cv.disc(516, 196, 16, CORAL)
    cv.disc(511, 190, 5, WHITE, 0.9)
    # head shape
    cv.rrect(352, 262, 328, 268, 92, OUTLINE)
    cv.rrect(360, 270, 312, 252, 86, CREAM)
    # soft cheek shading under the face
    cv.ellipse(516, 500, 130, 34, CREAM_DK, 0.5)

    # --- face: big glossy eyes, happy brows, blush, smile
    # eyebrows (happy arcs)
    cv.arc_discs(452, 372, 52, math.pi * 1.15, math.pi * 1.85, 6, OUTLINE)
    cv.arc_discs(588, 372, 52, math.pi * 1.15, math.pi * 1.85, 6, OUTLINE)
    # eyes
    cv.ellipse(452, 402, 31, 42, EYE)
    cv.ellipse(588, 402, 31, 42, EYE)
    # eye shine
    cv.disc(442, 386, 11, WHITE)
    cv.disc(578, 386, 11, WHITE)
    cv.disc(462, 414, 5, WHITE, 0.85)
    cv.disc(598, 414, 5, WHITE, 0.85)
    # blush
    cv.ellipse(412, 462, 30, 17, BLUSH, 0.6)
    cv.ellipse(620, 462, 30, 17, BLUSH, 0.6)
    # smile (open, joyful arc)
    cv.arc_discs(516, 442, 46, math.pi * 0.15, math.pi * 0.85, 7, OUTLINE)

    # --- coffee cup, held up high in the raised hand (lowered and shifted
    # left so the handle clears the face; handle on the outer side, hand
    # underneath the cup)
    # steam first (behind the cup rim, drifting left of the head)
    steam = [(246, 372, 17), (256, 338, 14), (242, 304, 11),
             (290, 364, 15), (282, 330, 12), (294, 298, 10)]
    for (x, y, r) in steam:
        cv.disc(x, y, r, WHITE, 0.5)
    # handle (ring) on the cup's outer (left) side
    cv.disc(160, 478, 36, OUTLINE)
    cv.disc(160, 478, 28, MUSTARD)
    cv.disc(160, 478, 17, BG_BOT)
    # cup body: tapered trapezoid, outline then fill
    cv.poly([(172, 400), (352, 400), (332, 556), (192, 556)], OUTLINE)
    cv.poly([(180, 408), (344, 408), (326, 548), (198, 548)], MUSTARD)
    # cup shading: soft darker edge on the right
    cv.poly([(308, 408), (344, 408), (326, 548), (296, 548)], MUSTARD_DK, 0.45)
    # sleeve with a tiny heart
    cv.poly([(180, 464), (344, 464), (336, 522), (188, 522)], SLEEVE)
    cv.heart(262, 493, 13, CORAL)
    # coffee surface + latte heart
    cv.ellipse(262, 402, 84, 13, COFFEE)
    cv.ellipse(262, 402, 68, 10, COFFEE_LT)
    cv.heart(262, 402, 9, (255, 243, 220), 0.95)
    # hand holding the cup from underneath
    cv.disc(262, 552, 22, OUTLINE)
    cv.disc(262, 552, 16, CREAM)


def main():
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(outdir, exist_ok=True)
    cv = Canvas(W, H)
    draw(cv)
    path = os.path.join(outdir, "entry.png")
    size = write_png(cv, path)
    print("wrote %s (%d bytes, %dx%d)" % (path, size, W, H))
    return 0


if __name__ == "__main__":
    sys.exit(main())
