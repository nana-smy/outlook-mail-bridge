"""Generate the application icon (binary output is not committed)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 1024


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def build() -> Image.Image:
    base = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))

    gradient = Image.new("RGBA", (SIZE, SIZE))
    gdraw = ImageDraw.Draw(gradient)
    top = (38, 134, 224)
    bottom = (12, 84, 158)
    for y in range(SIZE):
        ratio = y / (SIZE - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3))
        gdraw.line((0, y, SIZE, y), fill=color + (255,))

    base.paste(gradient, (0, 0), rounded_mask(SIZE, int(SIZE * 0.22)))

    draw = ImageDraw.Draw(base)
    left, right = SIZE * 0.20, SIZE * 0.80
    top_y, bottom_y = SIZE * 0.29, SIZE * 0.71
    draw.rounded_rectangle(
        (left, top_y, right, bottom_y), radius=int(SIZE * 0.055), fill=(255, 255, 255, 255)
    )
    draw.line(
        [(left + SIZE * 0.035, top_y + SIZE * 0.045), (SIZE * 0.5, SIZE * 0.52)],
        fill=(38, 134, 224, 255),
        width=int(SIZE * 0.035),
        joint="curve",
    )
    draw.line(
        [(right - SIZE * 0.035, top_y + SIZE * 0.045), (SIZE * 0.5, SIZE * 0.52)],
        fill=(38, 134, 224, 255),
        width=int(SIZE * 0.035),
        joint="curve",
    )
    badge_center = (SIZE * 0.72, SIZE * 0.72)
    badge_radius = SIZE * 0.115
    draw.ellipse(
        (
            badge_center[0] - badge_radius,
            badge_center[1] - badge_radius,
            badge_center[0] + badge_radius,
            badge_center[1] + badge_radius,
        ),
        fill=(24, 128, 56, 255),
        outline=(255, 255, 255, 255),
        width=int(SIZE * 0.018),
    )
    return base


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    image = build()
    image.save(out_dir / "icon.png")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    image.save(out_dir / "icon.ico", sizes=sizes)
    print("written", out_dir / "icon.ico")


if __name__ == "__main__":
    main()
