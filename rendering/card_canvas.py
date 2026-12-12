from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..core.diagnostics import get_plugin_logger


logger = get_plugin_logger()
DRAW_SCALE = 4
OUTPUT_SCALE = 2
PALETTES = {
    "dark": {"bg": "#101b21", "panel": "#223746", "soft": "#29404f", "ink": "#eef5fa", "muted": "#afc3d0", "line": "#46606e", "accent": "#a1dee8"},
    "light": {"bg": "#e8f0f2", "panel": "#fbfdfd", "soft": "#f2f7f7", "ink": "#18343d", "muted": "#526e76", "line": "#b7ced2", "accent": "#2f7182"},
}


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False):
    suffix = "Bold" if bold else "Regular"
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        f"/system/fonts/NotoSansCJK-{suffix}.ttc",
        f"/usr/share/fonts/opentype/noto/NotoSansCJK-{suffix}.ttc",
        f"/usr/share/fonts/truetype/noto/NotoSansCJK-{suffix}.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    raise RuntimeError("未找到中文字体，请安装 Noto CJK 或文泉驿字体后重试")


def lines(text: str, width: int, size: int, bold: bool = False) -> list[str]:
    face = font(size, bold)
    result = []
    for paragraph in str(text).split("\n"):
        line = ""
        for char in paragraph:
            if line and face.getlength(line + char) > width:
                before, separator, after = (line + char).rpartition(" ")
                if separator and before.strip():
                    result.append(before.rstrip())
                    line = after.lstrip()
                else:
                    result.append(line.rstrip())
                    line = char.lstrip()
            else:
                line += char
        result.append(line.rstrip())
    return result or [""]


def text_height(text: str, width: int, size: int, bold: bool = False) -> int:
    return len(lines(text, width, size, bold)) * (size + 9)


def episode_label(item, on_date=None, *, schedule=None, airing_at=None) -> str:
    """Resolve an episode label from the plugin schedule and its airing instant."""
    try:
        from ..core.episodes import episode_label as resolve_episode_label
    except ModuleNotFoundError:
        return ""
    return str(resolve_episode_label(item, on_date, schedule=schedule, airing_at=airing_at) or "")


def header_layout(title: str, caption: str, width: int) -> tuple[int, int]:
    title_y = 54
    text_width = width - 64 - 240
    caption_y = max(120, title_y + text_height(title, text_width, 46, True) + 12)
    divider_y = max(180, caption_y + text_height(caption, text_width, 26) + 22)
    return caption_y, divider_y


def _scale_points(value, factor: int):
    if isinstance(value, (tuple, list)):
        return tuple(_scale_points(part, factor) for part in value)
    return value * factor


class _ScaledDraw:
    """Draw with logical-pixel coordinates onto the supersampled image."""

    def __init__(self, image: Image.Image, factor: int):
        self._draw = ImageDraw.Draw(image)
        self._factor = factor

    def text(self, xy, text, *, font, **kwargs):
        scaled_font = font.font_variant(size=round(font.size * self._factor))
        if "stroke_width" in kwargs:
            kwargs["stroke_width"] = round(kwargs["stroke_width"] * self._factor)
        return self._draw.text(_scale_points(xy, self._factor), text, font=scaled_font, **kwargs)

    def rounded_rectangle(self, box, radius=0, *, width=1, **kwargs):
        return self._draw.rounded_rectangle(
            _scale_points(box, self._factor),
            radius=round(radius * self._factor),
            width=round(width * self._factor),
            **kwargs,
        )

    def polygon(self, points, *, width=1, **kwargs):
        return self._draw.polygon(
            _scale_points(points, self._factor), width=round(width * self._factor), **kwargs
        )

    def arc(self, box, start, end, *, width=1, **kwargs):
        return self._draw.arc(
            _scale_points(box, self._factor),
            start,
            end,
            width=round(width * self._factor),
            **kwargs,
        )

    def line(self, points, *, width=1, **kwargs):
        scaled_width = round(width * self._factor)
        return self._draw.line(
            _scale_points(points, self._factor), width=scaled_width, **kwargs
        )


class CardCanvas:
    def __init__(self, width: int, height: int, theme: str):
        if theme not in PALETTES:
            raise ValueError("card_theme must be dark or light")
        if height > 30000:
            raise ValueError("番组内容过多，请缩小推送范围后再生成图片")
        self.colors = PALETTES[theme]
        self.width = width
        self.height = max(height, 300)
        self.image = Image.new(
            "RGB",
            (width * DRAW_SCALE, self.height * DRAW_SCALE),
            self.colors["bg"],
        )
        self.draw = _ScaledDraw(self.image, DRAW_SCALE)

    def text(self, x: int, y: int, text: str, size: int, color: str = "ink", bold: bool = False, width: int | None = None) -> int:
        wrapped = lines(text, width or self.width - x - 32, size, bold)
        for line in wrapped:
            self.draw.text((x, y), line, font=font(size, bold), fill=self.colors[color])
            y += size + 9
        return y

    def panel(self, box, fill="panel", radius=10):
        self.draw.rounded_rectangle(box, radius=radius, fill=self.colors[fill], outline=self.colors["line"], width=1)

    def notice_heading(self, x: int, center_y: int, text: str, mode: str, size: int = 24) -> int:
        ink = self.colors["accent"]
        if mode == "update":
            self.draw.rounded_rectangle((x, center_y - 12, x + 26, center_y + 12), radius=5, outline=ink, width=2)
            self.draw.polygon(((x + 10, center_y - 6), (x + 10, center_y + 6), (x + 18, center_y)), fill=ink)
        else:
            self.draw.arc((x + 4, center_y - 12, x + 22, center_y + 6), 180, 360, fill=ink, width=2)
            self.draw.line(
                ((x + 4, center_y - 3), (x + 4, center_y + 5), (x + 1, center_y + 8), (x + 25, center_y + 8), (x + 22, center_y + 5), (x + 22, center_y - 3)),
                fill=ink, width=2, joint="curve",
            )
            self.draw.arc((x + 10, center_y + 7, x + 16, center_y + 14), 0, 180, fill=ink, width=2)
            self.draw.line((x + 13, center_y - 15, x + 13, center_y - 12), fill=ink, width=2)

        face = font(size, True)
        box = face.getbbox(text)
        self.draw.text((x + 40, center_y - (box[1] + box[3]) / 2), text, font=face, fill=ink)
        return int(face.getlength(text)) + 40

    def cover(self, path: Path | None, box):
        x, y, width, height = box
        if path is not None:
            try:
                pixel_box = _scale_points(box, DRAW_SCALE)
                pixel_x, pixel_y, pixel_width, pixel_height = pixel_box
                with Image.open(path) as original:
                    image = ImageOps.fit(
                        original.convert("RGB"),
                        (pixel_width, pixel_height),
                        method=Image.Resampling.LANCZOS,
                    )
                mask = Image.new("L", (pixel_width, pixel_height))
                ImageDraw.Draw(mask).rounded_rectangle(
                    (0, 0, pixel_width, pixel_height), radius=6 * DRAW_SCALE, fill=255
                )
                self.image.paste(image, (pixel_x, pixel_y), mask)
                return
            except (OSError, ValueError) as exc:
                logger.warning("[anime] 封面读取失败，将显示占位：%s", exc)
        self.panel((x, y, x + width, y + height), "soft", 6)
        label = "暂无封面" if width >= 100 else "动画"
        self.text(x + 10, y + height // 2 - 12, label, 14, "muted", width=width - 20)

    def header(self, title: str, caption: str, count: int):
        caption_y, divider_y = header_layout(title, caption, self.width)
        left = 64
        right = self.width - 64
        count_text = f"{count} 部"
        count_width = int(font(32).getlength(count_text)) + 1
        self.text(left, 54, title, 46, bold=True, width=self.width - 64 - 240)
        self.text(left, caption_y, caption, 26, "muted", width=self.width - 64 - 240)
        self.text(right - count_width, 72, count_text, 32, "muted", width=count_width)
        self.draw.line((left, divider_y, right, divider_y), fill=self.colors["line"])

    def footer(self, y: int):
        self.draw.line((64, y, self.width - 64, y), fill=self.colors["line"])
        self.text(64, y + 16, "按排期提醒 · 临时改期以官方信息为准", 18, "muted")

    def save(self, output: Path) -> Path:
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        final = self.image.resize(
            (self.width * OUTPUT_SCALE, self.height * OUTPUT_SCALE),
            Image.Resampling.LANCZOS,
        )
        final.save(output, format="PNG", optimize=True)
        return output
