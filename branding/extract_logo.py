#!/usr/bin/env python3
"""Extract the Aarivyn emblem and wordmark from the supplied square logo.

The square artwork also carries an older tagline, which is excluded. Pixels of
the emblem and wordmark are copied unchanged through shape-following mattes
(the same mattes the banner renderer uses) onto a uniform obsidian ground, so a
faint rectangle behind the wordmark in the source does not come along.

The result is a raster extraction. Replace it with an export from the original
vector master when one becomes available.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from render_banner import BRANDING_DIR, emblem_matte, glyph_matte, hex_rgb, load_config

SOURCE = BRANDING_DIR / "source" / "original-logo-square.jpg"
# Measured on the 1146x1148 source: emblem, then wordmark (with its blue glint).
# The old tagline occupies rows 916-952 and is deliberately outside both boxes.
EMBLEM_BOX = (286, 260, 850, 726)
WORDMARK_BOX = (185, 786, 942, 876)
PADDING_PX = 56


def extract(source: Path = SOURCE) -> Image.Image:
    rgb = np.asarray(Image.open(source).convert("RGB"), np.float32)
    lum = rgb.mean(axis=2)
    alpha = np.maximum(emblem_matte(lum, EMBLEM_BOX), glyph_matte(lum, [WORDMARK_BOX], threshold=10))
    ground = hex_rgb(load_config()["palette"]["obsidian"])
    out = ground * (1 - alpha[..., None]) + rgb * alpha[..., None]

    ys, xs = np.nonzero(alpha > 0.02)
    x0, x1 = max(xs.min() - PADDING_PX, 0), min(xs.max() + PADDING_PX + 1, rgb.shape[1])
    y0, y1 = max(ys.min() - PADDING_PX, 0), min(ys.max() + PADDING_PX + 1, rgb.shape[0])
    return Image.fromarray(np.clip(out[y0:y1, x0:x1] + 0.5, 0, 255).astype(np.uint8), "RGB")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("output", type=Path, help="PNG to write, e.g. profile/assets/aarivyn-logo.png")
    args = ap.parse_args(argv)
    logo = extract()
    logo.save(args.output)
    print(f"wrote {args.output} ({logo.width}x{logo.height})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
