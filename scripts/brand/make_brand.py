#!/usr/bin/env python3
"""Generate HA brand PNGs (icon, logo) for the awtrix integration. Needs ImageMagick (`magick`)."""

import subprocess
import tempfile
from pathlib import Path

TILE = "#14171C"
FRAME = "#3A3F47"
SCREEN = "#0B0D10"
ACCENT = "#3DB8FF"
RAINBOW = ["#FF4D4D", "#FF9F1C", "#FFE14D", "#4DDB6A", "#3DB8FF", "#7A6BFF", "#E05CFF"]
# Static bold face (Debian/Ubuntu fonts-noto-core); variable fonts render at their default weight in ImageMagick.
FONT = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
OUT = Path(__file__).resolve().parents[2] / "custom_components/awtrix/brand"
NAME = "AWTRIX"
LOGO_W = 400

# 3x5 pixel font; "AWTRIX" is drawn on the LED matrix with a one-LED dark border.
GLYPHS = {
    "A": [".#.", "#.#", "###", "#.#", "#.#"],
    "W": ["#.#", "#.#", "#.#", "###", "#.#"],
    "T": ["###", ".#.", ".#.", ".#.", ".#."],
    "R": ["##.", "#.#", "##.", "#.#", "#.#"],
    "I": ["#", "#", "#", "#", "#"],
    "X": ["#.#", "#.#", ".#.", "#.#", "#.#"],
}


def matrix() -> list[str]:
    text = [".".join(GLYPHS[ch][r] for ch in NAME) for r in range(5)]
    blank = "." * (len(text[0]) + 2)
    return [blank, *("." + row + "." for row in text), blank]


def icon_svg() -> str:
    grid = matrix()
    cols, rows, pitch, led = len(grid[0]), len(grid), 9.0, 7.2
    gw, gh = cols * pitch, rows * pitch
    ix, iy, iw, ih = (256 - gw) / 2 - 4, (256 - gh) / 2 - 4, gw + 8, gh + 8
    x0, y0 = (256 - gw) / 2 + (pitch - led) / 2, (256 - gh) / 2 + (pitch - led) / 2
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">',
        f'<rect width="256" height="256" rx="56" fill="{TILE}"/>',
        f'<rect x="{ix - 10}" y="{iy - 10}" width="{iw + 20}" height="{ih + 20}" rx="16" fill="{FRAME}"/>',
        f'<rect x="{ix}" y="{iy}" width="{iw}" height="{ih}" rx="8" fill="{SCREEN}"/>',
    ]
    for r, line in enumerate(grid):
        for c, ch in enumerate(line):
            on = ch == "#"
            fill = (
                RAINBOW[min(c * len(RAINBOW) // cols, len(RAINBOW) - 1)]
                if on
                else "#fff"
            )
            parts.append(
                f'<rect x="{x0 + c * pitch:.1f}" y="{y0 + r * pitch:.1f}" width="{led}" height="{led}" '
                f'rx="1.6" fill="{fill}" opacity="{1 if on else 0.07}"/>'
            )
    parts.append("</svg>")
    return "\n".join(parts)


def run(*args):
    subprocess.run([str(a) for a in args], check=True)


def raster(svg: Path, w: int, h: int, out: Path):
    run(
        "magick",
        "-background",
        "none",
        "-density",
        1200,
        svg,
        "-resize",
        f"{w}x{h}",
        f"PNG32:{out}",
    )


def logo(icon_png: Path, scale: int, out: Path):
    s = scale
    run(
        "magick",
        "-size", f"{LOGO_W * s}x{160 * s}", "xc:none",
        "(", icon_png, "-resize", f"{120 * s}x{120 * s}", ")",
        "-geometry", f"+{20 * s}+{20 * s}", "-composite",
        "-font", FONT,
        "-fill", ACCENT, "-pointsize", 14 * s, "-kerning", 2.5 * s,
        "-annotate", f"+{160 * s}+{52 * s}", "INTEGRATION",
        "-fill", "#1F2328", "-pointsize", 56 * s, "-kerning", -1 * s,
        "-annotate", f"+{158 * s}+{112 * s}", NAME,
        f"PNG32:{out}",
    )  # fmt: skip


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "icon.svg").write_text(icon_svg())
        for name, n in (("icon.png", 256), ("icon@2x.png", 512)):
            raster(t / "icon.svg", n, n, OUT / name)
        for name, s in (("logo.png", 1), ("logo@2x.png", 2)):
            logo(OUT / ("icon.png" if s == 1 else "icon@2x.png"), s, OUT / name)


if __name__ == "__main__":
    main()
