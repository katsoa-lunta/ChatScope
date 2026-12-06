"""Render docs/demo.png from real FastEmbed CLI output on synthetic chat data.

Run from any directory with Python 3.12+ and the optional demo dependencies::

    python -m pip install fastembed pillow
    python -m tools.make_demo_image

The script rebuilds an ignored index under data/demo_image, runs three real
queries against tests/fixtures/sample_chat.json, and draws their unedited stdout
as a terminal-style image. Set CHATSCOPE_MONO_FONT and CHATSCOPE_CJK_FONT to
override the default Windows fonts on other platforms.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "sample_chat.json"
DATA_DIR = ROOT / "data" / "demo_image"
OUTPUT = ROOT / "docs" / "demo.png"

QUERIES = (
    ("sweet drink", "奶茶"),
    ("team up for a game tonight", "开黑"),
    ("discounted fitness membership", "健身房年卡"),
)

COLORS = {
    "background": "#10131a",
    "titlebar": "#191d27",
    "border": "#2d3442",
    "text": "#e5e7eb",
    "muted": "#8b95a7",
    "prompt": "#7ee787",
    "score": "#7dd3fc",
    "highlight": "#a7f3d0",
}


def run_cli(*args: str) -> str:
    """Run the real CLI and return stdout; never substitute canned demo results."""
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    command = [
        sys.executable,
        "-m",
        "chatscope.cli",
        "--embedder",
        "fastembed",
        "--data-dir",
        str(DATA_DIR),
        *args,
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            f"ChatScope command failed ({result.returncode}): {result.stderr.strip()}"
        )
    return result.stdout.strip()


def collect_demo_lines() -> list[tuple[str, str]]:
    build_output = run_cli(
        "build",
        "--export",
        str(FIXTURE),
        "--max-messages",
        "5",
        "--rebuild",
    )
    if "14 条消息" not in build_output or "4 个块" not in build_output:
        raise RuntimeError(f"Unexpected synthetic-fixture build output: {build_output}")

    lines = [
        ("# Real CLI output | synthetic fixture only | BAAI/bge-small-zh-v1.5", "muted"),
        ("", "text"),
    ]
    for index, (query, expected_text) in enumerate(QUERIES):
        output = run_cli("query", query, "--top-k", "1")
        if expected_text not in output:
            raise RuntimeError(f"Query {query!r} did not return {expected_text!r}: {output}")

        lines.append((f'$ chatscope --embedder fastembed query "{query}" --top-k 1', "prompt"))
        for output_line in output.splitlines():
            color = "score" if output_line.startswith("[1]") else "text"
            if expected_text in output_line:
                color = "highlight"
            lines.append((output_line, color))
        if index != len(QUERIES) - 1:
            lines.append(("", "text"))

    lines.extend(
        [
            ("", "text"),
            ("# English queries -> Chinese hits. No keyword overlap. No cloud API.", "muted"),
        ]
    )
    return lines


def load_font(size: int, env_name: str, candidates: tuple[str, ...]) -> ImageFont.FreeTypeFont:
    paths = [os.environ.get(env_name), *candidates]
    for candidate in paths:
        if candidate and Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    raise FileNotFoundError(
        f"No usable font for {env_name}; set it to a local .ttf/.otf font file."
    )


def terminal_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1 for char in text)


def draw_terminal_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    *,
    x: float,
    baseline: float,
    cell_width: float,
    color: str,
    mono_font: ImageFont.FreeTypeFont,
    cjk_font: ImageFont.FreeTypeFont,
) -> None:
    """Use terminal-style cells: ASCII is one cell and wide CJK glyphs are two."""
    cursor = x
    for char in text:
        wide = unicodedata.east_asian_width(char) in {"W", "F"}
        advance = cell_width * (2 if wide else 1)
        font = cjk_font if wide else mono_font
        glyph_width = draw.textlength(char, font=font)
        draw.text(
            (cursor + (advance - glyph_width) / 2, baseline),
            char,
            font=font,
            fill=color,
            anchor="ls",
        )
        cursor += advance


def render(lines: list[tuple[str, str]]) -> None:
    font_size = 22
    mono_font = load_font(
        font_size,
        "CHATSCOPE_MONO_FONT",
        (
            r"C:\Windows\Fonts\consola.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/System/Library/Fonts/Menlo.ttc",
        ),
    )
    cjk_font = load_font(
        font_size,
        "CHATSCOPE_CJK_FONT",
        (
            r"C:\Windows\Fonts\Noto Sans SC (TrueType).otf",
            r"C:\Windows\Fonts\msyh.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        ),
    )
    title_font = load_font(
        20,
        "CHATSCOPE_MONO_FONT",
        (
            r"C:\Windows\Fonts\consola.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/System/Library/Fonts/Menlo.ttc",
        ),
    )

    margin_x = 44
    content_top = 94
    line_height = 35
    cell_width = mono_font.getlength("M")
    max_columns = max(terminal_width(text) for text, _ in lines)
    width = max(1440, math.ceil(max_columns * cell_width + margin_x * 2))
    height = content_top + len(lines) * line_height + 42

    image = Image.new("RGB", (width, height), COLORS["background"])
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (1, 1, width - 2, height - 2),
        radius=18,
        outline=COLORS["border"],
        width=2,
    )
    draw.rounded_rectangle((1, 1, width - 2, 64), radius=18, fill=COLORS["titlebar"])
    draw.rectangle((1, 42, width - 2, 64), fill=COLORS["titlebar"])
    draw.line((1, 64, width - 1, 64), fill=COLORS["border"], width=1)

    for center_x, color in ((32, "#ff5f57"), (60, "#febc2e"), (88, "#28c840")):
        draw.ellipse((center_x - 7, 26, center_x + 7, 40), fill=color)
    title = "ChatScope | FastEmbed semantic search"
    title_width = draw.textlength(title, font=title_font)
    draw.text(
        ((width - title_width) / 2, 33),
        title,
        font=title_font,
        fill=COLORS["muted"],
        anchor="lm",
    )

    for index, (text, color_name) in enumerate(lines):
        y = content_top + index * line_height
        draw_terminal_line(
            draw,
            text,
            x=margin_x,
            baseline=y + 25,
            cell_width=cell_width,
            color=COLORS[color_name],
            mono_font=mono_font,
            cjk_font=cjk_font,
        )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT, optimize=True)
    print(f"Wrote {OUTPUT} ({width}x{height}) from {len(QUERIES)} real FastEmbed queries")


def main() -> None:
    render(collect_demo_lines())


if __name__ == "__main__":
    main()
