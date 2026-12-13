"""Safe brand-colour handling.

Only validated #RRGGBB values are ever emitted into CSS. Derived contrast
and hover colours are computed here so user input cannot inject arbitrary CSS.
"""
import hashlib
import re
from typing import Dict

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

COLOR_KEYS = (
    "color_primary",
    "color_secondary",
    "color_accent",
    "color_bg",
    "color_surface",
    "color_text",
    "color_muted",
)


def is_hex(value: str) -> bool:
    return bool(value and HEX.match(value.strip()))


def normalize_hex(value: str) -> str:
    """Return a lowercase #rrggbb or '' if the value is not a safe hex colour."""
    value = (value or "").strip()
    if not HEX.match(value):
        return ""
    return value.lower()


def _rgb(hex_color: str) -> tuple:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _luminance(hex_color: str) -> float:
    """Relative luminance (sRGB) used only for contrast decisions."""
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _rgb(hex_color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_text(hex_color: str) -> str:
    """Black or white text that remains readable on the given background."""
    return "#0b1b3a" if _luminance(hex_color) > 0.45 else "#ffffff"


def darken(hex_color: str, amount: float = 0.12) -> str:
    """Return a darker #rrggbb. amount is 0–1 of the channel value removed."""
    r, g, b = _rgb(hex_color)
    factor = max(0.0, 1.0 - amount)
    return "#{:02x}{:02x}{:02x}".format(
        int(r * factor), int(g * factor), int(b * factor)
    )


def palette_from(site: Dict[str, str]) -> Dict[str, str]:
    """Validated palette. Missing or invalid values fall back to the defaults."""
    from .settings_defs import DEFAULTS

    palette = {}
    for key in COLOR_KEYS:
        safe = normalize_hex(site.get(key, ""))
        palette[key] = safe or DEFAULTS[key]
    return palette


def branding_css(site: Dict[str, str]) -> str:
    """CSS custom properties for the configured palette. All values are safe hex."""
    p = palette_from(site)
    primary = p["color_primary"]
    secondary = p["color_secondary"]
    accent = p["color_accent"]
    return (
        ":root{\n"
        f"  --brand:{primary};\n"
        f"  --brand-dark:{secondary};\n"
        f"  --brand-on:{contrast_text(primary)};\n"
        f"  --accent:{accent};\n"
        f"  --accent-dark:{darken(accent)};\n"
        f"  --accent-on:{contrast_text(accent)};\n"
        f"  --bg:{p['color_bg']};\n"
        f"  --surface:{p['color_surface']};\n"
        f"  --ink:{p['color_text']};\n"
        f"  --ink-2:{p['color_text']};\n"
        f"  --text:{p['color_text']};\n"
        f"  --muted:{p['color_muted']};\n"
        f"  --panel:{p['color_surface']};\n"
        "}\n"
    )


def branding_version(site: Dict[str, str]) -> str:
    """Short stable token so browsers pick up palette changes."""
    p = palette_from(site)
    raw = "|".join(p[k] for k in COLOR_KEYS)
    return hashlib.sha256(raw.encode()).hexdigest()[:12]
