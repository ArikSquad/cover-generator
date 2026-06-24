#!/usr/bin/env python3

from __future__ import annotations

import argparse
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import requests
from bs4 import BeautifulSoup
from bs4.element import Tag
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from requests import Session

WIDTH: Final = 1584
HEIGHT: Final = 396
DEFAULT_USERNAME: Final = "ArikSquad"
CONTRIBUTIONS_RE: Final = re.compile(
    r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year",
    flags=re.IGNORECASE,
)


@dataclass
class ContributionCell:
    x: int
    y: int
    date: str
    count: int
    level: int


type Rgb = tuple[int, int, int]
type Rgba = tuple[int, int, int, int]
type Font = ImageFont.ImageFont | ImageFont.FreeTypeFont

BACKGROUND: Final[Rgba] = (7, 11, 18, 255)
TEXT: Final[Rgba] = (238, 246, 255, 255)
TEXT_ALT: Final[Rgba] = (238, 246, 255, 180)
MUTED: Final[Rgba] = (146, 169, 193, 255)
ACCENT: Final[Rgba] = (118, 196, 214, 255)
SUBTLE_LINE: Final[Rgba] = (143, 211, 190, 14)
PANEL: Final[Rgba] = (9, 16, 25, 112)
PANEL_STROKE: Final[Rgba] = (255, 255, 255, 20)
GRID_LEVELS: Final[tuple[Rgb, Rgb, Rgb, Rgb, Rgb]] = (
    (24, 33, 45),
    (33, 82, 91),
    (45, 119, 119),
    (75, 157, 146),
    (143, 211, 190),
)

MONTHS: Final = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def find_font(candidates: Iterable[str], size: int) -> Font:
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)

    raise FileNotFoundError(
        f"No usable font found for size {size}. Tried:\n" + "\n".join(candidates)
    )


FONT_BOLD = [
    "/usr/share/fonts/inter/InterVariable.ttf",
    "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
FONT_SEMIBOLD = [
    "/usr/share/fonts/inter/InterVariable.ttf",
    "/usr/share/fonts/opentype/inter/InterDisplay-SemiBold.otf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
FONT_REGULAR = [
    "/usr/share/fonts/inter/InterVariable.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
FONT_MONO = [
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
]


def fetch_contributions(
    username: str,
    *,
    session: Session | None = None,
    timeout: int = 20,
) -> tuple[list[ContributionCell], int]:
    url = f"https://github.com/users/{username}/contributions"
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; LinkedInCoverGenerator/2.0)",
        "Accept-Language": "en-US,en;q=0.9",
    }
    client = session or requests.Session()
    response = client.get(url, headers=headers, timeout=timeout)
    response.raise_for_status()
    html = response.text

    total = 0
    match = CONTRIBUTIONS_RE.search(html)
    if match:
        total = int(match.group(1).replace(",", ""))

    soup = BeautifulSoup(html, "html.parser")
    cells: list[ContributionCell] = []

    # GitHub exposes the calendar as SVG rects on some surfaces
    for rect in soup.find_all("rect"):
        has_contribution_data = rect.has_attr("data-date") and rect.has_attr("data-count")
        if has_contribution_data and (cell := parse_cell(rect)):
            cells.append(cell)

    if not cells:
        for el in soup.select("[data-date][data-count]"):
            if cell := parse_cell(el):
                cells.append(cell)

    if not cells:
        cells = parse_table_cells(soup)

    if not cells:
        raise RuntimeError("Could not parse contribution cells from GitHub response.")
    return cells, total


def parse_cell(element: Tag) -> ContributionCell | None:
    try:
        x = int(float(str(element.get("x", "0"))))
        y = int(float(str(element.get("y", "0"))))
        date = str(element["data-date"])
        count = int(str(element["data-count"]))
        level = int(str(element.get("data-level", "0")))
    except (TypeError, ValueError, KeyError):
        return None
    return ContributionCell(x=x, y=y, date=date, count=count, level=level)


def parse_table_cells(soup: BeautifulSoup) -> list[ContributionCell]:
    cells: list[ContributionCell] = []
    for row_index, row in enumerate(soup.select("table.ContributionCalendar-grid tr")):
        for col_index, cell in enumerate(row.select("td.ContributionCalendar-day")):
            date = str(cell.get("data-date", ""))
            level = str(cell.get("data-level", "0"))
            if not date:
                continue
            try:
                cells.append(
                    ContributionCell(
                        x=col_index,
                        y=max(0, row_index - 1),
                        date=date,
                        count=0,
                        level=int(level),
                    )
                )
            except (TypeError, ValueError):
                continue
    return cells


def normalize_cells(cells: list[ContributionCell]) -> tuple[list[list[int]], list[str]]:
    xs = sorted({c.x for c in cells})
    ys = sorted({c.y for c in cells})
    x_map = {x: i for i, x in enumerate(xs)}
    y_map = {y: i for i, y in enumerate(ys)}

    rows, cols = len(ys), len(xs)
    grid = [[0 for _ in range(cols)] for _ in range(rows)]
    date_grid = [["" for _ in range(cols)] for _ in range(rows)]

    for c in cells:
        row = y_map[c.y]
        col = x_map[c.x]
        grid[row][col] = max(0, min(4, c.level))
        date_grid[row][col] = c.date

    month_for_col: list[str] = []
    for col in range(cols):
        d = ""
        for row in range(rows):
            if date_grid[row][col]:
                d = date_grid[row][col]
                break
        if d:
            month_for_col.append(MONTHS[int(d[5:7]) - 1])
        else:
            month_for_col.append("")
    return grid, month_for_col


def blend_rgb(a: Rgb, b: Rgb, t: float) -> Rgb:
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def draw_background(img: Image.Image) -> None:
    draw = ImageDraw.Draw(img, "RGBA")
    top = (8, 12, 20)
    bottom = (11, 20, 28)
    for y in range(HEIGHT):
        draw.line((0, y, WIDTH, y), fill=(*blend_rgb(top, bottom, y / HEIGHT), 255))

    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow, "RGBA")
    glow_draw.ellipse((-260, -210, 560, 500), fill=(38, 134, 137, 52))
    glow_draw.ellipse((1000, -260, 1780, 420), fill=(70, 90, 142, 32))
    glow_draw.ellipse((520, 280, 1260, 640), fill=(60, 141, 123, 18))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(88)))

    draw = ImageDraw.Draw(img, "RGBA")
    draw.line((64, 326, WIDTH - 64, 326), fill=SUBTLE_LINE, width=1)


def blur_panel(
    img: Image.Image,
    bounds: tuple[int, int, int, int],
    *,
    radius: int,
    fill: Rgba,
    outline: Rgba,
) -> None:
    blurred = img.filter(ImageFilter.GaussianBlur(radius))
    mask = Image.new("L", (WIDTH, HEIGHT), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle(bounds, radius=24, fill=255)
    img.paste(blurred, (0, 0), mask)

    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay, "RGBA")
    overlay_draw.rounded_rectangle(bounds, radius=24, fill=fill, outline=outline, width=1)
    img.alpha_composite(overlay)


def month_markers(month_for_col: list[str]) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    prev: str | None = None
    for i, m in enumerate(month_for_col):
        if m and m != prev:
            out.append((i, m))
            prev = m
    return out


def draw_graph(
    draw: ImageDraw.ImageDraw,
    grid: list[list[int]],
    month_for_col: list[str],
    origin_x: int,
    origin_y: int,
) -> None:
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    cell = 18
    gap = 5
    month_font = find_font(FONT_REGULAR, 14)

    for col, mon in month_markers(month_for_col):
        x = origin_x + col * (cell + gap)
        draw.text((x, origin_y - 30), mon, font=month_font, fill=(160, 180, 198, 190))

    for col in range(cols):
        for row in range(rows):
            x = origin_x + col * (cell + gap)
            y = origin_y + row * (cell + gap)
            level = max(0, min(4, int(grid[row][col])))
            fill = (*GRID_LEVELS[level], 255)
            draw.rounded_rectangle(
                (x, y, x + cell, y + cell),
                radius=4,
                fill=fill,
            )


def draw_legend(draw: ImageDraw.ImageDraw, x: int, y: int) -> None:
    font = find_font(FONT_REGULAR, 14)
    draw.text((x, y - 1), "Less", font=font, fill=(146, 169, 193, 170))
    cursor = x + 38
    for color in GRID_LEVELS:
        draw.rounded_rectangle(
            (cursor, y + 2, cursor + 13, y + 15),
            radius=4,
            fill=(*color, 255),
        )
        cursor += 18
    draw.text((cursor + 2, y - 1), "More", font=font, fill=(146, 169, 193, 170))


def render_cover(
    grid: list[list[int]],
    month_for_col: list[str],
    total_contributions: int,
    output: Path,
    *,
    name: str = DEFAULT_USERNAME,
) -> Path:
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 255))
    draw_background(img)

    name_font = find_font(FONT_BOLD, 34)
    meta_font = find_font(FONT_REGULAR, 18)
    label_font = find_font(FONT_SEMIBOLD, 13)

    text_panel_bounds = (54, 74, 262, 248)
    blur_panel(
        img,
        text_panel_bounds,
        radius=18,
        fill=(10, 20, 29, 96),
        outline=(255, 255, 255, 15),
    )

    graph_x = 307
    graph_y = 120
    panel_bounds = (300, 78, WIDTH - 58, 306)
    blur_panel(img, panel_bounds, radius=20, fill=PANEL, outline=PANEL_STROKE)
    draw = ImageDraw.Draw(img, "RGBA")
    draw_graph(draw, grid, month_for_col, graph_x, graph_y)
    draw_legend(draw, WIDTH - 245, 283)

    total_text = (
        f"{total_contributions:,} contributions" if total_contributions else "GitHub activity"
    )
    draw.rounded_rectangle((72, 98, 130, 101), radius=2, fill=ACCENT)
    draw.text((72, 113), name, font=name_font, fill=TEXT)
    draw.text((72, 157), total_text, font=meta_font, fill=(177, 198, 218, 220))
    draw.text((72, 196), "LAST 12 MONTHS", font=label_font, fill=(203, 221, 235, 170))

    output.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(output, optimize=True)
    return output


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate a cover image from GitHub contributions."
    )
    parser.add_argument("--username", default=DEFAULT_USERNAME, help="GitHub username")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("output.png"),
        help="Output image path",
    )
    parser.add_argument("--name", default=DEFAULT_USERNAME, help="Display name")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        cells, total = fetch_contributions(args.username)
    except (requests.RequestException, RuntimeError) as exc:
        message = f"Failed to fetch GitHub contributions for {args.username}: {exc}"
        raise SystemExit(message) from exc

    grid, month_for_col = normalize_cells(cells)
    render_cover(
        grid=grid,
        month_for_col=month_for_col,
        total_contributions=total,
        output=args.output,
        name=args.name,
    )

    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
