"""Original header illustration for CareFlow AI (drawn in code, free to use): a medical cross built from a network
of connected nodes, with circuit traces flowing to the right. If a licensed photo named hero.jpg sits next to
app.py, the app shows that instead."""

import math
import random


def svg(width: int = 760, height: int = 420) -> str:
    rng = random.Random(4)
    parts = [f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" role="img" '
             'aria-label="Network of connected points forming a medical cross, with circuit lines" '
             'style="width:100%;height:auto;display:block;border-radius:14px">',
             '<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#061A33"/>'
             '<stop offset="1" stop-color="#0B3566"/></linearGradient>'
             '<radialGradient id="glow" cx="0.32" cy="0.5" r="0.45"><stop offset="0" stop-color="#1E90FF" stop-opacity=".35"/>'
             '<stop offset="1" stop-color="#1E90FF" stop-opacity="0"/></radialGradient></defs>',
             f'<rect width="{width}" height="{height}" fill="url(#bg)"/><rect width="{width}" height="{height}" fill="url(#glow)"/>']
    # circuit traces flowing right
    for _ in range(26):
        y = rng.randint(30, height - 30)
        x = rng.randint(300, 420)
        pts = [(x, y)]
        while x < width - 20:
            x += rng.randint(40, 110)
            pts.append((min(x, width - 10), y))
            if rng.random() < 0.45:
                y = max(20, min(height - 20, y + rng.choice([-1, 1]) * rng.randint(15, 45)))
                pts.append((min(x, width - 10), y))
        d = " ".join(f"{'M' if i == 0 else 'L'}{px},{py}" for i, (px, py) in enumerate(pts))
        parts.append(f'<path d="{d}" fill="none" stroke="#3AA0FF" stroke-opacity="{rng.uniform(.25, .6):.2f}" stroke-width="1.5"/>')
        ex, ey = pts[-1]
        parts.append(f'<circle cx="{ex}" cy="{ey}" r="3" fill="#7CC4FF"/>')
        if rng.random() < 0.4:
            parts.append(f'<rect x="{pts[1][0] - 6}" y="{pts[1][1] - 4}" width="12" height="8" rx="2" fill="#5DB2FF" fill-opacity=".55"/>')
    # medical cross made of nodes
    cx, cy, arm, half = 240, height // 2, 120, 42
    def inside(px, py):
        return (abs(px - cx) <= half and abs(py - cy) <= arm) or (abs(py - cy) <= half and abs(px - cx) <= arm)
    nodes = []
    while len(nodes) < 70:
        px, py = rng.uniform(cx - arm, cx + arm), rng.uniform(cy - arm, cy + arm)
        if inside(px, py):
            nodes.append((px, py))
    corners = [(cx - half, cy - arm), (cx + half, cy - arm), (cx + half, cy - half), (cx + arm, cy - half), (cx + arm, cy + half),
               (cx + half, cy + half), (cx + half, cy + arm), (cx - half, cy + arm), (cx - half, cy + half), (cx - arm, cy + half),
               (cx - arm, cy - half), (cx - half, cy - half)]
    nodes += corners
    for i, (ax, ay) in enumerate(nodes):
        near = sorted(range(len(nodes)), key=lambda j: math.dist((ax, ay), nodes[j]))[1:4]
        for j in near:
            if j > i or i >= len(nodes) - len(corners):
                bx, by = nodes[j]
                parts.append(f'<line x1="{ax:.1f}" y1="{ay:.1f}" x2="{bx:.1f}" y2="{by:.1f}" stroke="#8FD0FF" stroke-opacity=".45" stroke-width="1"/>')
    outline = " ".join(f"{px},{py}" for px, py in corners)
    parts.append(f'<polygon points="{outline}" fill="none" stroke="#BDE3FF" stroke-width="2.2" stroke-linejoin="round"/>')
    for px, py in nodes:
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{rng.uniform(1.8, 3.4):.1f}" fill="#D6EEFF"/>')
    parts.append("</svg>")
    return "".join(parts)
