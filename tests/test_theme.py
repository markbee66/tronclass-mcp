"""Native themes must stay readable and support the advertised Streamlit version."""
import tomllib

from tronclass.config import ROOT


def contrast(first, second):
    def luminance(color):
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
                  for value in channels]
        return sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

    values = sorted((luminance(first), luminance(second)))
    return (values[1] + 0.05) / (values[0] + 0.05)


def test_native_light_and_dark_themes_have_readable_text_and_controls():
    theme = tomllib.loads((ROOT / ".streamlit/config.toml").read_text(encoding="utf-8"))["theme"]
    for mode in ("light", "dark"):
        colors = theme[mode]
        for surface in ("backgroundColor", "secondaryBackgroundColor"):
            assert contrast(colors["textColor"], colors[surface]) >= 4.5
            assert contrast(colors["primaryColor"], colors[surface]) >= 3
    # Global colors override both variants, which would make the dark view light again.
    assert "backgroundColor" not in theme and "textColor" not in theme
