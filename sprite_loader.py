import json
import os

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap


def calculate_frame_params(image: QImage):
    """Calculate frame dimensions for a horizontal sprite strip.

    Rule: each frame is square with side length == image height, so
        frame_width  = image.height()
        frame_height = image.height()
        frame_count  = image.width() // frame_width
    """
    frame_width = image.height()
    frame_height = image.height()
    frame_count = image.width() // frame_width if frame_width > 0 else 0
    return frame_width, frame_count, frame_height


def load_sprite_sheet(filepath: str, animation_name: str):
    """Load a horizontal sprite sheet and slice it into per-frame QPixmaps.

    Returns a dict {name, frame_count, frame_width, frame_height, frames}
    or None if the file cannot be read / contains no frames.
    """
    pixmap = QPixmap(filepath)
    if pixmap.isNull():
        return None

    image = pixmap.toImage()
    if image.isNull():
        return None

    frame_width, frame_count, frame_height = calculate_frame_params(image)
    if frame_count == 0:
        return None

    frames = []
    for i in range(frame_count):
        rect = QRect(i * frame_width, 0, frame_width, frame_height)
        frames.append(pixmap.copy(rect))

    return {
        "name": animation_name,
        "frame_count": frame_count,
        "frame_width": frame_width,
        "frame_height": frame_height,
        "frames": frames,
    }


def load_all_sprites(character_folder: str) -> dict:
    """Load every recognized animation strip from a character folder.

    Required: idle, walk, jump. Optional emotions: happy, cheerful, angry,
    annoyed (loaded only if present, silently skipped otherwise).
    """
    animations = {}
    if not os.path.isdir(character_folder):
        return animations

    required = ("idle", "walk", "jump")
    optional = ("happy", "cheerful", "angry", "annoyed")

    for name in required + optional:
        fpath = os.path.join(character_folder, f"{name}.png")
        if not os.path.exists(fpath):
            continue
        data = load_sprite_sheet(fpath, name)
        if data is not None:
            animations[name] = data

    return animations


def generate_fallback_assets(character_folder: str) -> None:
    """Create colored pixel-art placeholder sprite strips on first run.

    Every generated strip is a single 64x64 frame (width == height, so
    frame_count == 1) which is valid under the slicing rules.
    """
    os.makedirs(character_folder, exist_ok=True)

    color_map = {
        "idle": (90, 160, 255),
        "walk": (120, 210, 130),
        "jump": (255, 205, 90),
        "happy": (255, 150, 190),
        "cheerful": (150, 230, 210),
        "angry": (255, 95, 95),
        "annoyed": (200, 160, 255),
    }

    for name, rgb in color_map.items():
        path = os.path.join(character_folder, f"{name}.png")
        if os.path.exists(path):
            continue
        _write_placeholder(path, rgb)


def _write_placeholder(path: str, rgb) -> None:
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, False)
    painter.setPen(Qt.NoPen)

    # Simple blocky "creature": body + two eyes, drawn on a pixel grid.
    body = QColor(*rgb)
    dark = QColor(30, 30, 40)
    painter.fillRect(QRect(12, 16, 40, 40), body)
    painter.fillRect(QRect(12, 12, 40, 8), body)
    painter.fillRect(QRect(20, 30, 6, 8), dark)
    painter.fillRect(QRect(38, 30, 6, 8), dark)
    painter.fillRect(QRect(24, 44, 16, 4), dark)
    painter.end()

    pixmap.save(path, "PNG")


def load_config(character_folder: str) -> dict:
    """Load config.json from the character folder, filling in defaults."""
    defaults = {
        "scale": 1.0,
        "fps": 12,
        "walk_speed": 2,
        "gravity": 0.5,
    }

    config_path = os.path.join(character_folder, "config.json")

    if not os.path.exists(config_path):
        try:
            os.makedirs(character_folder, exist_ok=True)
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(defaults, f, indent=2)
        except OSError:
            pass
        return dict(defaults)

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return dict(defaults)
        for key, value in defaults.items():
            data.setdefault(key, value)
        return data
    except (json.JSONDecodeError, OSError):
        return dict(defaults)
