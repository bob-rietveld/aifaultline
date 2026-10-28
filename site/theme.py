"""The site's colour tokens, generated from three inputs (2026-10-27).

Linear rebuilt its themes in a perceptual colour space so that a whole theme
follows from a base colour, an accent and a contrast setting, instead of
~100 hand-picked variables per mode ("How we redesigned the Linear UI",
linear.app/now, 2024). We do the same on a small scale, stdlib only: every
neutral is a step on one lightness ladder in OKLCH, tinted with the brand
ink's hue, so steps look evenly spaced in light and dark mode alike, and a
higher contrast setting (for `prefers-contrast: more`) just widens the
ladder. The light ladder reproduces the design system's Stripe values
(Midnight Ink #061b31, slate #50617a, Frost hairlines); the dark ladder keeps
the hue but drops most of its chroma, the way Linear's 2026 refresh moved
from blue-ish to neutral greys, so dark mode reads calm rather than navy.

`css()` returns the :root blocks for BASE_CSS; `contrast()` is the WCAG
ratio the tests check every text token against.
"""
import math

# The three inputs.
BASE_HUE = 252          # Midnight Ink's hue
ACCENT = {"light": "#533afd", "dark": "#9a8cff"}  # the one Indigo accent
CONTRAST = {"normal": 0.0, "more": 1.0}

# Lightness ladder per mode: (L at normal contrast, L at more contrast, chroma).
# Surfaces first, then lines, then text.
LADDER = {
    "light": {
        "page":           (1.000, 1.000, 0.000),
        "band":           (0.984, 0.984, 0.005),   # quiet surface (charts, code)
        "hover":          (0.970, 0.960, 0.007),   # row hover, active nav item
        "grid":           (0.942, 0.880, 0.014),   # hairlines
        "border-control": (0.656, 0.520, 0.027),   # inputs
        "ink-2":          (0.488, 0.360, 0.045),   # secondary text
        "ink-1":          (0.219, 0.150, 0.051),   # primary text
    },
    "dark": {
        "page":           (0.180, 0.150, 0.012),
        "band":           (0.208, 0.180, 0.013),
        "hover":          (0.236, 0.215, 0.015),
        "grid":           (0.286, 0.400, 0.016),
        "border-control": (0.500, 0.620, 0.020),
        "ink-2":          (0.790, 0.880, 0.018),
        "ink-1":          (0.965, 0.990, 0.004),
    },
}

# Semantic colours stay hand-picked: they carry meaning (stance), not structure.
FIXED = {
    "light": {"agree": "#0570de", "mixed": "#c97f00", "disagree": "#df1b41", "unknown": "#64748d",
              "gain": "#16803c", "loss": "#df1b41", "on-stance": "#ffffff", "on-mixed": "#061b31",
              "on-accent": "#ffffff"},
    "dark": {"agree": "#7ab8ff", "mixed": "#ffb35c", "disagree": "#ff8a9a", "unknown": "#a3b3c4",
             "gain": "#5fd38a", "loss": "#ff8a9a", "on-stance": "#10141a", "on-mixed": "#10141a",
             "on-accent": "#10141a"},
}


def _lin_to_srgb(c):
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _srgb_to_lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def oklch(L, C, h):
    """OKLCH -> '#rrggbb' (Björn Ottosson's OKLab matrices), clipped to sRGB."""
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
           -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
           -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_)
    return "#" + "".join(f"{round(_lin_to_srgb(c) * 255):02x}" for c in rgb)


def to_oklch(hexc):
    r, g, b = (_srgb_to_lin(int(hexc[i:i + 2], 16) / 255) for i in (1, 3, 5))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    bb = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return L, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360


def luminance(hexc):
    r, g, b = (_srgb_to_lin(int(hexc[i:i + 2], 16) / 255) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg, bg):
    hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def tokens(mode, level="normal"):
    """Every colour token for one mode at one contrast level."""
    t = CONTRAST[level]
    out = {name: oklch(lo + (hi - lo) * t, c, BASE_HUE) for name, (lo, hi, c) in LADDER[mode].items()}
    out["border"] = out["grid"]
    out["surface-1"] = out["page"]
    acc = ACCENT[mode]
    L, C, h = to_oklch(acc)
    out["accent"] = acc
    out["accent-hover"] = oklch(L - 0.06, C, h) if mode == "light" else oklch(L + 0.06, C * 0.85, h)
    # the accent's own hairline (link underlines, ghost buttons) and its tint
    out["border-ghost"] = oklch(0.81 if mode == "light" else 0.42, C * 0.34, h)
    out["accent-soft"] = oklch(0.95 if mode == "light" else 0.26, C * 0.2, h)
    out["selection"] = oklch(0.90 if mode == "light" else 0.34, C * 0.35, h)
    out.update(FIXED[mode])
    return out


def _block(tok):
    return "".join(f"--{k}:{v}; " for k, v in tok.items()).strip()


def css():
    light, dark = tokens("light"), tokens("dark")
    light_more, dark_more = tokens("light", "more"), tokens("dark", "more")
    # dark mode follows the device only (the theme button was cut on 2026-10-24)
    lines = ["/* Generated by site/theme.py from three inputs (base hue, accent, contrast). */",
             f":root {{ color-scheme: light; {_block(light)} }}",
             f"@media (prefers-color-scheme: dark) {{ :root {{ color-scheme: dark; {_block(dark)} }} }}",
             "@media (prefers-contrast: more) { :root { "
             + _block({k: light_more[k] for k in LADDER["light"]}) + f" --border:{light_more['grid']}; }} }}",
             "@media (prefers-contrast: more) and (prefers-color-scheme: dark) { :root { "
             + _block({k: dark_more[k] for k in LADDER["dark"]}) + f" --border:{dark_more['grid']}; }} }}"]
    return "\n".join(lines)


if __name__ == "__main__":
    for mode in ("light", "dark"):
        for level in ("normal", "more"):
            tok = tokens(mode, level)
            print(mode, level, {k: tok[k] for k in LADDER[mode]})
            for fg in ("ink-1", "ink-2", "accent"):
                for bg in ("page", "band", "hover"):
                    print(f"  {fg} on {bg}: {contrast(tok[fg], tok[bg]):.2f}")
