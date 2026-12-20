#!/usr/bin/env python3
"""Generate HA brand PNGs (icon, logo) for the awtrix integration. Needs ImageMagick (`magick`)."""

import subprocess
import tempfile
from pathlib import Path

BLUE = "#1E6FD9"
# Static bold face (Debian/Ubuntu fonts-noto-core); variable fonts render at their default weight in ImageMagick.
FONT = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
OUT = Path(__file__).resolve().parents[2] / "custom_components/awtrix/brand"
NAME = "AWTRIX"
LOGO_W = 400

# Wide pixel clock reading "9:41" in a 3x5 font, 13 columns x 5 rows.
CLOCK = [
    "###...#.#..#.",
    "#.#.#.#.#.##.",
    "###...###..#.",
    "..#.#...#..#.",
    "###.....#.###",
]


def icon_svg() -> str:
    cols, rows, pitch, led = len(CLOCK[0]), len(CLOCK), 14, 11
    gx = (256 - cols * pitch) / 2 + (pitch - led) / 2
    gy = (256 - rows * pitch) / 2 + (pitch - led) / 2
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">',
        f'<rect width="256" height="256" rx="56" fill="{BLUE}"/>',
        '<rect x="20" y="74" width="216" height="108" rx="18" fill="#fff"/>',
        f'<rect x="30" y="84" width="196" height="88" rx="10" fill="{BLUE}"/>',
    ]
    for r, line in enumerate(CLOCK):
        for c, ch in enumerate(line):
            op = 1 if ch == "#" else 0.25
            parts.append(
                f'<rect x="{gx + c * pitch}" y="{gy + r * pitch}" width="{led}" height="{led}" '
                f'rx="2.5" fill="#fff" opacity="{op}"/>'
            )
    parts.append("</svg>")
    return "\n".join(parts)


def run(*args):
    subprocess.run([str(a) for a in args], check=True)


def raster(svg: Path, w: int, h: int, out: Path):
    run("magick", "-background", "none", "-density", 1200, svg, "-resize", f"{w}x{h}", f"PNG32:{out}")


def logo(icon_png: Path, scale: int, out: Path):
    s = scale
    run(
        "magick",
        "-size", f"{LOGO_W * s}x{160 * s}", "xc:none",
        "(", icon_png, "-resize", f"{120 * s}x{120 * s}", ")",
        "-geometry", f"+{20 * s}+{20 * s}", "-composite",
        "-font", FONT,
        "-fill", BLUE, "-pointsize", 14 * s, "-kerning", 2.5 * s,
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
