#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M. - pure-Python cartoon rasterizer, no deps."""
import math, os, struct, zlib

W = H = 1024
SS = 2                      # supersample factor for anti-aliasing
SW, SH = W * SS, H * SS
buf = [bytearray(SW * 3) for _ in range(SH)]

def C(hexstr):
    h = hexstr.lstrip('#')
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

def span(y, x0, x1, col):
    if y < 0 or y >= SH:
        return
    x0 = max(0, int(round(x0))); x1 = min(SW, int(round(x1)))
    if x1 <= x0:
        return
    buf[y][x0 * 3:x1 * 3] = bytes(col) * (x1 - x0)

def blend_span(y, x0, x1, col, a):
    if y < 0 or y >= SH:
        return
    x0 = max(0, int(round(x0))); x1 = min(SW, int(round(x1)))
    row = buf[y]; ia = 1.0 - a
    for x in range(x0, x1):
        i = x * 3
        row[i]     = int(row[i] * ia + col[0] * a)
        row[i + 1] = int(row[i + 1] * ia + col[1] * a)
        row[i + 2] = int(row[i + 2] * ia + col[2] * a)

def fill_polys(polys, col, alpha=1.0):
    """Even-odd scanline fill of one or more polygons (coords in output px)."""
    pts = [[(x * SS, y * SS) for x, y in p] for p in polys]
    ys = [y for p in pts for _, y in p]
    y0 = max(0, int(math.floor(min(ys)))); y1 = min(SH - 1, int(math.ceil(max(ys))))
    edges = []
    for p in pts:
        n = len(p)
        for i in range(n):
            x1, yy1 = p[i]; x2, yy2 = p[(i + 1) % n]
            if yy1 != yy2:
                edges.append((yy1, yy2, x1, x2))
    for y in range(y0, y1 + 1):
        yc = y + 0.5
        xs = []
        for yy1, yy2, x1, x2 in edges:
            if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                xs.append(x1 + (yc - yy1) * (x2 - x1) / (yy2 - yy1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            if alpha >= 1.0:
                span(y, xs[i], xs[i + 1], col)
            else:
                blend_span(y, xs[i], xs[i + 1], col, alpha)

def poly(points, col, alpha=1.0):
    fill_polys([points], col, alpha)

def ellipse(cx, cy, rx, ry, col, alpha=1.0, rot=0.0):
    pts = []
    for i in range(72):
        t = 2 * math.pi * i / 72
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        if rot:
            c, s = math.cos(rot), math.sin(rot)
            ex, ey = ex * c - ey * s, ex * s + ey * c
        pts.append((cx + ex, cy + ey))
    poly(pts, col, alpha)

def ring(cx, cy, rx, ry, wdt, col, alpha=1.0):
    outer = [(cx + rx * math.cos(2 * math.pi * i / 72),
              cy + ry * math.sin(2 * math.pi * i / 72)) for i in range(72)]
    inner = [(cx + (rx - wdt) * math.cos(2 * math.pi * i / 72),
              cy + (ry - wdt) * math.sin(2 * math.pi * i / 72)) for i in range(72)]
    fill_polys([outer, inner], col, alpha)

def rect(x0, y0, x1, y1, col, alpha=1.0):
    poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], col, alpha)

def rrect(x0, y0, x1, y1, r, col, alpha=1.0):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0),
                       (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(13):
            t = math.radians(a0 + 90 * i / 12)
            pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
    poly(pts, col, alpha)

def line(x1, y1, x2, y2, wdt, col, alpha=1.0):
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L * wdt / 2, dx / L * wdt / 2
    poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
          (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col, alpha)
    ellipse(x1, y1, wdt / 2, wdt / 2, col, alpha)
    ellipse(x2, y2, wdt / 2, wdt / 2, col, alpha)

def arc_line(cx, cy, r, a0, a1, wdt, col, alpha=1.0):
    steps = max(8, int(abs(a1 - a0) / 6))
    prev = None
    for i in range(steps + 1):
        t = math.radians(a0 + (a1 - a0) * i / steps)
        p = (cx + r * math.cos(t), cy + r * math.sin(t))
        if prev:
            line(prev[0], prev[1], p[0], p[1], wdt, col, alpha)
        prev = p

def pie(cx, cy, r, a0, a1, col, alpha=1.0, ry=None):
    ry = r if ry is None else ry
    pts = [(cx, cy)]
    steps = max(8, int(abs(a1 - a0) / 4))
    for i in range(steps + 1):
        t = math.radians(a0 + (a1 - a0) * i / steps)
        pts.append((cx + r * math.cos(t), cy + ry * math.sin(t)))
    poly(pts, col, alpha)

def grad_rect(x0, y0, x1, y1, top, bot):
    for y in range(int(y0 * SS), int(y1 * SS)):
        t = (y / SS - y0) / max(1.0, (y1 - y0))
        col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        span(y, x0 * SS, x1 * SS, col)

INK = C('#1d2438')

def eye(cx, cy, r, look=(0, 0), wide=False):
    ellipse(cx, cy, r, r * (1.25 if wide else 1.1), C('#ffffff'))
    ellipse(cx + look[0] * r * 0.4, cy + look[1] * r * 0.4, r * 0.48, r * 0.55, INK)
    ellipse(cx + look[0] * r * 0.4 - r * 0.16, cy + look[1] * r * 0.4 - r * 0.2,
            r * 0.16, r * 0.16, C('#ffffff'))

def closed_eye(cx, cy, r):
    arc_line(cx, cy - r * 0.4, r, 25, 155, max(3.0, r * 0.32), INK)

def smile(cx, cy, r, open_mouth=False):
    if open_mouth:
        pie(cx, cy, r, 10, 170, C('#7a2e35'), ry=r * 1.15)
        pie(cx, cy + r * 0.42, r * 0.62, 15, 165, C('#e56b7a'), ry=r * 0.6)
    else:
        arc_line(cx, cy - r * 0.55, r, 25, 155, max(3.5, r * 0.3), INK)

def blush(cx, cy, r):
    ellipse(cx, cy, r, r * 0.55, C('#ff9db0'), alpha=0.65)

def sparkle(cx, cy, r, col):
    poly([(cx, cy - r), (cx + r * 0.22, cy - r * 0.22), (cx + r, cy),
          (cx + r * 0.22, cy + r * 0.22), (cx, cy + r),
          (cx - r * 0.22, cy + r * 0.22), (cx - r, cy),
          (cx - r * 0.22, cy - r * 0.22)], col)

def note(cx, cy, s, col):
    ellipse(cx, cy, 13 * s, 10 * s, col, rot=-0.35)
    line(cx + 11 * s, cy - 2 * s, cx + 11 * s, cy - 46 * s, 5 * s, col)
    poly([(cx + 11 * s, cy - 46 * s), (cx + 34 * s, cy - 38 * s),
          (cx + 34 * s, cy - 20 * s), (cx + 11 * s, cy - 28 * s)], col)

def shadow(cx, cy, rx):
    ellipse(cx, cy, rx, rx * 0.16, C('#5d87a3'), alpha=0.45)

def scene_back():
    # dark kitchen at night
    grad_rect(0, 0, W, H, C('#0a0f2b'), C('#182048'))
    for x, y, r in ((60, 200, 3), (940, 320, 3), (40, 520, 2.5), (965, 620, 3),
                    (70, 760, 2.5), (950, 120, 2.5), (30, 90, 2.5)):
        ellipse(x, y, r, r, C('#cfe4ff'), alpha=0.8)
    # moon window, top right
    rrect(872, 34, 996, 168, 14, C('#2b3568'))
    rrect(884, 46, 984, 156, 10, C('#101a45'))
    ellipse(945, 88, 27, 27, C('#f7e9a8'))
    ellipse(933, 80, 24, 24, C('#101a45'))
    line(934, 46, 934, 156, 6, C('#2b3568'))
    # wall clock showing exactly 3:00, top left
    ellipse(72, 86, 56, 56, C('#f4f1e4'))
    ring(72, 86, 56, 56, 9, C('#e04f5f'))
    for i in range(12):
        t = math.radians(i * 30)
        line(72 + 40 * math.sin(t), 86 - 40 * math.cos(t),
             72 + 47 * math.sin(t), 86 - 47 * math.cos(t), 4, INK)
    line(72, 86, 72, 52, 7, INK)          # minute hand straight up
    line(72, 86, 100, 86, 9, INK)         # hour hand on the 3
    ellipse(72, 86, 6, 6, C('#e04f5f'))
    # floor + cold light spilling out of the open fridge
    rect(0, 952, W, H, C('#0d1330'))
    poly([(170, 958), (850, 958), (990, 1024), (30, 1024)], C('#bfe8ff'), alpha=0.30)
    poly([(260, 958), (760, 958), (860, 1024), (160, 1024)], C('#dff6ff'), alpha=0.28)

def fridge():
    # open door, swung to the right, bottles in its racks
    poly([(856, 96), (962, 150), (962, 920), (856, 958)], C('#aebfd2'))
    poly([(872, 140), (946, 182), (946, 884), (872, 914)], C('#cfe0ef'))
    for y in (330, 560, 790):
        poly([(872, y), (946, y - 34), (946, y - 12), (872, y + 22)], C('#8fa9c2'))
    for x, y, col in ((892, 300, '#e04f5f'), (922, 288, '#f2b134'),
                      (892, 530, '#57b26a'), (922, 518, '#7a5fd0'),
                      (900, 758, '#f27d4f')):
        rrect(x - 13, y - 66, x + 13, y, 9, C(col))
        rect(x - 6, y - 82, x + 6, y - 62, C(col))
    # cabinet
    rrect(118, 58, 872, 962, 34, C('#8fa9c2'))
    rrect(130, 70, 860, 950, 28, C('#d7e6f2'))
    grad_rect(152, 92, 838, 928, C('#eaf9ff'), C('#a9d6ec'))
    # fridge bulb glow, top centre
    ellipse(495, 168, 280, 82, C('#fff6c9'), alpha=0.5)
    ellipse(495, 150, 150, 52, C('#fffbe0'), alpha=0.65)
    rrect(452, 92, 538, 122, 14, C('#fff3a6'))
    # shelves
    for y in (372, 642, 884):
        rect(152, y, 838, y + 16, C('#ffffff'), alpha=0.92)
        rect(152, y + 16, 838, y + 24, C('#7fb2cf'), alpha=0.8)
    # crisper drawer hint at the very bottom
    rrect(190, 894, 800, 924, 12, C('#ffffff'), alpha=0.35)

def disco_ball(cx=495, cy=196, r=52):
    line(cx, 118, cx, cy - r, 5, C('#5d87a3'))
    ellipse(cx, cy, r, r, C('#cfd8ff'))
    for dy in (-0.66, -0.33, 0.0, 0.33, 0.66):
        wdt = r * math.sqrt(max(0.05, 1 - dy * dy))
        line(cx - wdt, cy + dy * r, cx + wdt, cy + dy * r, 3, C('#8d9be0'))
    for fx in (0.35, 0.7, 1.0):
        ring(cx, cy, r * fx, r, 3, C('#8d9be0'))
    for x, y, col in ((cx - 26, cy - 24, '#ff8fab'), (cx + 18, cy - 34, '#ffe066'),
                      (cx + 30, cy + 12, '#6ee7c8'), (cx - 34, cy + 20, '#7cc7ff'),
                      (cx + 2, cy + 30, '#c39bff')):
        ellipse(x, y, 9, 9, C(col))
    # coloured light flecks thrown across the shelves
    for x, y, col in ((250, 300, '#ff8fab'), (740, 290, '#ffe066'),
                      (300, 560, '#6ee7c8'), (700, 580, '#ff8fab'),
                      (210, 470, '#ffe066'), (790, 460, '#7cc7ff'),
                      (380, 800, '#c39bff'), (640, 820, '#ffe066')):
        ellipse(x, y, 16, 9, C(col), alpha=0.5, rot=0.5)
    sparkle(cx - 84, cy - 30, 17, C('#ffffff'))
    sparkle(cx + 88, cy + 18, 13, C('#ffffff'))
    sparkle(cx + 60, cy - 72, 11, C('#ffe066'))

def milk_bouncer(cx, base):
    """Milk carton on the door of the party: shades, crossed arms, clipboard."""
    shadow(cx, base + 8, 74)
    # legs / shoes
    line(cx - 26, base - 26, cx - 34, base, 17, C('#33415e'))
    line(cx + 26, base - 26, cx + 36, base, 17, C('#33415e'))
    ellipse(cx - 40, base + 2, 24, 10, INK); ellipse(cx + 42, base + 2, 24, 10, INK)
    # carton body with folded gable top
    rrect(cx - 62, base - 212, cx + 62, base - 18, 12, C('#ffffff'))
    poly([(cx - 62, base - 212), (cx, base - 262), (cx + 62, base - 212)], C('#e8f2fa'))
    line(cx, base - 262, cx, base - 212, 5, C('#b9d2e4'))
    rect(cx - 62, base - 150, cx + 62, base - 96, C('#3f8fd2'))   # blue band
    ellipse(cx, base - 123, 26, 17, C('#ffffff'))
    ellipse(cx, base - 123, 15, 10, C('#3f8fd2'))
    # sunglasses, dead serious
    rrect(cx - 52, base - 202, cx - 6, base - 172, 9, INK)
    rrect(cx + 6, base - 202, cx + 52, base - 172, 9, INK)
    line(cx - 8, base - 190, cx + 8, base - 190, 7, INK)
    line(cx - 44, base - 198, cx - 24, base - 178, 6, C('#7cc7ff'))
    line(cx + 14, base - 198, cx + 34, base - 178, 6, C('#7cc7ff'))
    line(cx - 18, base - 158, cx + 18, base - 158, 6, INK)        # flat mouth
    # crossed arms
    line(cx - 60, base - 92, cx + 44, base - 52, 23, C('#9db8cc'))
    line(cx - 60, base - 92, cx + 44, base - 52, 16, C('#f2f7fc'))
    line(cx + 60, base - 92, cx - 44, base - 52, 23, C('#9db8cc'))
    line(cx + 60, base - 92, cx - 44, base - 52, 16, C('#e2eef8'))
    ellipse(cx + 48, base - 50, 14, 12, C('#ffd9b3'))
    ellipse(cx - 48, base - 50, 14, 12, C('#ffd9b3'))
    # velvet rope in front of him
    line(cx - 96, base - 30, cx - 96, base + 4, 8, C('#c9a227'))
    ellipse(cx - 96, base - 36, 10, 10, C('#e8c84a'))
    arc_line(cx - 48, base - 78, 52, 15, 165, 9, C('#c92a42'))

def guilty_cake(cx, base):
    """Cake with a bite missing, pretending it was never touched."""
    shadow(cx, base + 8, 92)
    line(cx - 34, base - 22, cx - 44, base, 15, C('#8a5a3b'))
    line(cx + 34, base - 22, cx + 46, base, 15, C('#8a5a3b'))
    ellipse(cx - 50, base + 2, 22, 10, INK); ellipse(cx + 52, base + 2, 22, 10, INK)
    # plate
    ellipse(cx, base - 16, 108, 20, C('#ffffff'))
    ellipse(cx, base - 20, 108, 18, C('#dbe9f4'))
    # sponge layers
    rrect(cx - 84, base - 128, cx + 84, base - 22, 14, C('#f7d08a'))
    rect(cx - 84, base - 88, cx + 84, base - 66, C('#ff8fab'))
    rect(cx - 84, base - 52, cx + 84, base - 38, C('#fff3d6'))
    # frosting cap with drips
    rrect(cx - 90, base - 168, cx + 90, base - 116, 22, C('#fff7fb'))
    for dx, ln in ((-70, 30), (-38, 18), (0, 34), (38, 20), (70, 28)):
        rrect(cx + dx - 13, base - 132, cx + dx + 13, base - 132 + ln, 12, C('#fff7fb'))
    # THE BITE: scalloped chunk gone from the top-right corner
    for dx, dy, r in ((92, -162, 26), (70, -178, 22), (98, -132, 20)):
        ellipse(cx + dx, base + dy, r, r, C('#e6f5fc'))
    # cherry, shifted guiltily to one side
    line(cx - 52, base - 178, cx - 34, base - 208, 5, C('#3e7d4e'))
    ellipse(cx - 56, base - 168, 21, 21, C('#e02444'))
    ellipse(cx - 63, base - 176, 7, 7, C('#ffb3c2'))
    # face: eyes slid sideways toward the bite, tiny innocent whistle mouth
    eye(cx - 34, base - 96, 15, look=(1, -0.4))
    eye(cx + 22, base - 96, 15, look=(1, -0.4))
    ring(cx - 4, base - 58, 10, 10, 5, INK)
    blush(cx - 58, base - 72, 14); blush(cx + 48, base - 72, 14)
    # crumbs trailing away + one crumb on its cheek
    ellipse(cx + 34, base - 70, 6, 6, C('#e8b96a'))
    for dx, dy in ((104, -6), (128, 0), (150, -4)):
        ellipse(cx + dx, base + dy, 7, 6, C('#e8b96a'))
    # hands behind back
    line(cx - 82, base - 84, cx - 104, base - 44, 15, C('#f7d08a'))
    line(cx + 82, base - 84, cx + 104, base - 44, 15, C('#f7d08a'))

def pizza_dj(cx, base):
    """Leftover pizza slice DJing the party, headphones on, decks spinning."""
    shadow(cx, base + 10, 190)
    # slice: crust arc on top, point down behind the decks
    crust = [(cx + 122 * math.cos(math.radians(180 + 180 * i / 24)),
              base - 236 + 88 * math.sin(math.radians(180 + 180 * i / 24)))
             for i in range(25)]
    poly(crust + [(cx, base - 18)], C('#f6c453'))
    inner = [(cx + 104 * math.cos(math.radians(180 + 180 * i / 24)),
              base - 230 + 74 * math.sin(math.radians(180 + 180 * i / 24)))
             for i in range(25)]
    poly(inner + [(cx, base - 44)], C('#ffd166'))
    # crust band
    arc_line(cx, base - 236, 122, 180, 360, 30, C('#e09a3e'))
    # pepperoni + basil
    for dx, dy, r in ((-68, -240, 24), (66, -246, 24), (-32, -176, 21),
                      (44, -164, 20), (2, -116, 18)):
        ellipse(cx + dx, base + dy, r, r, C('#c92a42'))
        ellipse(cx + dx, base + dy, r - 7, r - 7, C('#e04f5f'))
    for dx, dy in ((-84, -196), (86, -200), (-4, -216)):
        ellipse(cx + dx, base + dy, 14, 8, C('#57b26a'), rot=0.6)
    # cheese drip off one corner
    rrect(cx - 120, base - 250, cx - 98, base - 186, 10, C('#ffd166'))
    ellipse(cx - 109, base - 178, 12, 12, C('#ffd166'))
    # face: eyes closed, lost in the music; big open grin
    closed_eye(cx - 44, base - 212, 19)
    closed_eye(cx + 44, base - 212, 19)
    smile(cx, base - 176, 30, open_mouth=True)
    blush(cx - 78, base - 186, 15); blush(cx + 78, base - 186, 15)
    # headphones
    arc_line(cx, base - 228, 130, 195, 345, 16, C('#33415e'))
    rrect(cx - 150, base - 270, cx - 108, base - 198, 17, C('#e04f5f'))
    rrect(cx + 108, base - 270, cx + 150, base - 198, 17, C('#e04f5f'))
    ellipse(cx - 129, base - 234, 12, 19, C('#ffb3c2'))
    ellipse(cx + 129, base - 234, 12, 19, C('#ffb3c2'))
    # arms reaching to the decks, one hand scratching a record
    line(cx - 88, base - 148, cx - 140, base - 78, 20, C('#f6c453'))
    line(cx + 88, base - 148, cx + 128, base - 104, 20, C('#f6c453'))
    ellipse(cx - 142, base - 74, 16, 14, C('#ffd9b3'))
    ellipse(cx + 130, base - 100, 16, 14, C('#ffd9b3'))
    # DJ booth / decks on the shelf
    rrect(cx - 216, base - 74, cx + 216, base + 4, 14, C('#33415e'))
    rrect(cx - 216, base - 74, cx + 216, base - 52, 12, C('#46587a'))
    for dx, lab in ((-128, '#e04f5f'), (128, '#3f8fd2')):
        ellipse(cx + dx, base - 58, 66, 21, C('#141a2e'))
        ellipse(cx + dx, base - 58, 46, 15, C('#232c47'))
        ellipse(cx + dx, base - 58, 20, 7, C(lab))
        ellipse(cx + dx, base - 58, 5, 3, C('#ffffff'))
    for i, col in enumerate(('#57b26a', '#ffe066', '#ff8fab', '#7cc7ff', '#c39bff')):
        rrect(cx - 44 + i * 20, base - 44, cx - 30 + i * 20, base - 30, 4, C(col))
    note(cx - 252, base - 250, 1.15, C('#e04f5f'))
    note(cx + 238, base - 300, 1.0, C('#3f8fd2'))
    note(cx + 262, base - 168, 0.8, C('#f2b134'))

def condiment(cx, base, body, cap, flip):
    """Ketchup / mustard bottle dancing, one arm up."""
    shadow(cx, base + 6, 44)
    line(cx - 16, base - 20, cx - 30 * flip, base, 13, C('#33415e'))
    line(cx + 16, base - 20, cx + 22 * flip, base - 14, 13, C('#33415e'))
    ellipse(cx - 36 * flip, base + 2, 18, 9, INK)
    ellipse(cx + 28 * flip, base - 12, 18, 9, INK)
    rrect(cx - 40, base - 168, cx + 40, base - 16, 18, C(body))
    poly([(cx - 24, base - 168), (cx + 24, base - 168),
          (cx + 11, base - 204), (cx - 11, base - 204)], C(body))
    rrect(cx - 12, base - 226, cx + 12, base - 200, 6, C(cap))
    closed_eye(cx - 15, base - 140, 11)
    closed_eye(cx + 15, base - 140, 11)
    smile(cx, base - 112, 17, open_mouth=True)
    blush(cx - 30, base - 118, 10); blush(cx + 30, base - 118, 10)
    line(cx - 38 * flip, base - 128, cx - 74 * flip, base - 196, 15, C(body))
    ellipse(cx - 76 * flip, base - 200, 12, 11, C('#ffd9b3'))
    line(cx + 38 * flip, base - 120, cx + 68 * flip, base - 84, 15, C(body))
    ellipse(cx + 70 * flip, base - 80, 12, 11, C('#ffd9b3'))

def egg(cx, base, s, shell, hat=None):
    shadow(cx, base + 5, 40 * s)
    line(cx - 14 * s, base - 16 * s, cx - 24 * s, base, 11 * s, C('#33415e'))
    line(cx + 14 * s, base - 16 * s, cx + 26 * s, base - 12 * s, 11 * s, C('#33415e'))
    ellipse(cx - 29 * s, base + 2, 15 * s, 8 * s, INK)
    ellipse(cx + 31 * s, base - 10 * s, 15 * s, 8 * s, INK)
    # egg body: narrow top, round bottom
    pts = []
    for i in range(60):
        t = 2 * math.pi * i / 60
        rx = 42 * s * (1 - 0.22 * max(0.0, -math.sin(t)))
        pts.append((cx + rx * math.cos(t), base - 78 * s + 62 * s * math.sin(t)))
    poly(pts, C(shell))
    closed_eye(cx - 15 * s, base - 92 * s, 10 * s)
    closed_eye(cx + 15 * s, base - 92 * s, 10 * s)
    smile(cx, base - 66 * s, 14 * s, open_mouth=True)
    blush(cx - 27 * s, base - 74 * s, 9 * s)
    blush(cx + 27 * s, base - 74 * s, 9 * s)
    if hat:
        poly([(cx - 20 * s, base - 128 * s), (cx + 20 * s, base - 128 * s),
              (cx + 4 * s, base - 178 * s)], C(hat))
        ellipse(cx + 4 * s, base - 180 * s, 9 * s, 9 * s, C('#ffffff'))

def eggs_conga(x0, base):
    """Four eggs in a conga line, hands on the shoulders ahead."""
    specs = [(0, 1.0, '#fff6e8', '#e04f5f'), (88, 0.94, '#f3e2c7', None),
             (172, 1.0, '#fff6e8', '#3f8fd2'), (256, 0.9, '#f3e2c7', None)]
    for dx, s, shell, hat in specs:
        egg(x0 + dx, base, s, shell, hat)
    for dx, s, _, _ in specs[1:]:       # arms forward onto the egg ahead
        line(x0 + dx - 34 * s, base - 84 * s, x0 + dx - 62, base - 96, 12, C('#f3e2c7'))
        ellipse(x0 + dx - 64, base - 97, 10, 9, C('#ffd9b3'))
    dx, s = specs[0][0], specs[0][1]    # leader waves a maraca
    line(x0 + dx + 36 * s, base - 88 * s, x0 + dx + 70, base - 150, 12, C('#fff6e8'))
    line(x0 + dx + 70, base - 150, x0 + dx + 78, base - 172, 8, C('#8a5a3b'))
    ellipse(x0 + dx + 82, base - 188, 19, 23, C('#57b26a'))
    ellipse(x0 + dx + 76, base - 196, 7, 9, C('#a8e6b0'))

def caught_cheese(cx, base):
    """Cheese wedge in front, frozen mid-dance, staring straight at YOU."""
    shadow(cx, base + 8, 104)
    line(cx - 40, base - 24, cx - 58, base, 16, C('#33415e'))
    line(cx + 40, base - 24, cx + 34, base - 30, 16, C('#33415e'))  # one foot still up
    ellipse(cx - 64, base + 2, 23, 10, INK)
    ellipse(cx + 40, base - 28, 23, 10, INK)
    # wedge: tall back on the left, point to the right
    poly([(cx - 96, base - 196), (cx - 96, base - 26), (cx + 104, base - 26)],
         C('#f2b134'))
    poly([(cx - 96, base - 196), (cx + 104, base - 26), (cx + 62, base - 78),
          (cx - 52, base - 196)], C('#ffd166'))
    line(cx - 96, base - 196, cx + 104, base - 26, 7, C('#d98e1b'))
    for dx, dy, r in ((-64, -66, 17), (-24, -44, 12), (-70, -128, 13),
                      (18, -34, 9), (-40, -96, 9)):
        ellipse(cx + dx, base + dy, r, r * 0.82, C('#e09a3e'))
    # arms thrown up in surrender / caught red-handed
    line(cx - 84, base - 110, cx - 138, base - 196, 18, C('#f2b134'))
    line(cx + 30, base - 84, cx + 96, base - 168, 18, C('#f2b134'))
    ellipse(cx - 141, base - 201, 15, 14, C('#ffd9b3'))
    ellipse(cx + 99, base - 173, 15, 14, C('#ffd9b3'))
    # HUGE wide eyes locked on the viewer, tiny O mouth, sweat drop flying
    eye(cx - 46, base - 118, 24, look=(0, 0.15), wide=True)
    eye(cx + 14, base - 118, 24, look=(0, 0.15), wide=True)
    arc_line(cx - 46, base - 140, 26, 205, 320, 7, INK)   # raised brows
    arc_line(cx + 14, base - 140, 26, 220, 335, 7, INK)
    ellipse(cx - 16, base - 66, 13, 16, C('#7a2e35'))
    blush(cx - 78, base - 84, 13); blush(cx + 44, base - 84, 13)
    poly([(cx + 74, base - 226), (cx + 58, base - 192), (cx + 90, base - 192)],
         C('#7cc7ff'))
    ellipse(cx + 74, base - 194, 16, 15, C('#7cc7ff'))
    ellipse(cx + 68, base - 200, 5, 6, C('#dff6ff'))
    sparkle(cx - 150, base - 120, 13, C('#ffffff'))

def pickle_jar(cx, base):
    """One pickle pressed to the glass of its jar, watching the party."""
    shadow(cx, base + 6, 52)
    rrect(cx - 46, base - 176, cx + 46, base - 8, 16, C('#bfe8c9'), alpha=0.55)
    rrect(cx - 40, base - 196, cx + 40, base - 168, 8, C('#c92a42'))
    for dx in (-24, 0, 24):
        ellipse(cx + dx, base - 84, 17, 66, C('#57b26a'))
        ellipse(cx + dx - 5, base - 110, 5, 22, C('#8fd694'))
    eye(cx - 13, base - 118, 11, look=(0.7, 0))
    eye(cx + 15, base - 118, 11, look=(0.7, 0))
    smile(cx + 1, base - 88, 13)
    ellipse(cx - 30, base - 60, 12, 12, C('#ffd9b3'))   # palm on the glass
    ellipse(cx + 32, base - 60, 12, 12, C('#ffd9b3'))
    rrect(cx - 46, base - 176, cx + 46, base - 8, 16, C('#ffffff'), alpha=0.16)
    line(cx - 30, base - 160, cx - 30, base - 40, 7, C('#ffffff'), alpha=0.55)

def draw():
    scene_back()
    fridge()
    disco_ball()
    milk_bouncer(262, 368)          # top shelf, working the door
    guilty_cake(688, 368)           # top shelf, bite missing
    condiment(238, 638, '#e02444', '#a31630', 1)    # ketchup dances
    condiment(752, 638, '#f2b134', '#d98e1b', -1)   # mustard dances
    pizza_dj(495, 638)              # middle shelf, the DJ
    pickle_jar(222, 880)            # bottom shelf, stuck in its jar
    eggs_conga(322, 880)            # bottom shelf conga line
    caught_cheese(726, 884)         # front and centre: CAUGHT

def write_png(path):
    # box-downsample SSxSS -> 1024x1024
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        r0, r1 = buf[2 * y], buf[2 * y + 1]
        for x in range(W):
            i = 6 * x
            raw.append((r0[i] + r0[i + 3] + r1[i] + r1[i + 3]) >> 2)
            raw.append((r0[i + 1] + r0[i + 4] + r1[i + 1] + r1[i + 4]) >> 2)
            raw.append((r0[i + 2] + r0[i + 5] + r1[i + 2] + r1[i + 5]) >> 2)
    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 2, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(bytes(raw), 9))
           + chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(png)
    return len(png)

def main():
    draw()
    os.makedirs('/output', exist_ok=True)
    n = write_png('/output/entry.png')
    os.chmod('/output/entry.png', 0o644)
    print('wrote /output/entry.png', n, 'bytes', W, 'x', H)
    try:
        os.makedirs('out', exist_ok=True)
        write_png(os.path.join('out', 'entry.png'))
        print('wrote out/entry.png')
    except OSError:
        pass  # grader cwd/repo may be read-only; /output/entry.png is primary

if __name__ == '__main__':
    main()
