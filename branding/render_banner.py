#!/usr/bin/env python3
"""Render the animated Aarivyn GitHub banner from the supplied artwork.

Pipeline
  1. Decompose the artwork once into layers (class Scene):
       plate      the artwork with its free-floating particles lifted out, the
                  retired tagline removed and an old editing smudge cleaned up
       catalogue  point particles found in the artwork (position, energy, tint),
                  plus particles synthesised behind the old dark card so the
                  field continues up to the lettering
       lockup     emblem and wordmark copied from the artwork through a matte
                  that follows their shape, and the descriptor and punchline set
                  in Inter; composited last and identical in every frame
  2. For each frame, move or modulate particles with functions that are periodic
     in the loop phase p in [0, 1), so the last frame flows into the first.
  3. Resample the master frame to the output profile and encode with FFmpeg,
     using one global palette and ordered dithering so that identical pixels
     quantise identically in every frame.

The motion is scientifically inspired (flow fields, curl noise, orbital and
vortex-ring motion) but it is a designed visualisation, not a physical
simulation. All randomness comes from the configured seed.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from PIL import Image, ImageDraw, ImageFont

BRANDING_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = BRANDING_DIR / "banner_config.json"


# --------------------------------------------------------------------------
# Image utilities
# --------------------------------------------------------------------------

def hex_rgb(value: str) -> np.ndarray:
    value = value.lstrip("#")
    return np.array([int(value[i:i + 2], 16) for i in (0, 2, 4)], np.float32)


def box_blur(a: np.ndarray, r: int) -> np.ndarray:
    """Edge-clamped box blur of radius r over the first two axes (cumulative sums)."""
    if r < 1:
        return a.astype(np.float32)
    out = a.astype(np.float32)
    for axis in (0, 1):
        n = out.shape[axis]
        pad = [(0, 0)] * out.ndim
        pad[axis] = (r + 1, r)
        c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis, dtype=np.float64)
        hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
        lo = np.take(c, np.arange(n), axis=axis)
        out = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return out


def gaussian_blur(a: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian approximation by three box passes.

    A box of radius r has variance r(r + 1) / 3, and the variances of successive
    passes add. Widths are restricted to odd integers, so (after Kovesi) some
    passes use radius r and the rest r + 1, choosing the split whose total is
    closest to sigma^2. Below 1 px a three-tap kernel [k, 1 - 2k, k] with
    variance 2k is used instead.
    """
    if sigma <= 0:
        return a.astype(np.float32)
    if sigma < 1.0:
        k = sigma * sigma / 2.0
        out = a.astype(np.float32)
        for axis in (0, 1):
            pad = [(0, 0)] * out.ndim
            pad[axis] = (1, 1)
            p = np.pad(out, pad, mode="edge")
            n = out.shape[axis]
            out = (k * np.take(p, np.arange(0, n), axis=axis)
                   + (1 - 2 * k) * np.take(p, np.arange(1, n + 1), axis=axis)
                   + k * np.take(p, np.arange(2, n + 2), axis=axis))
        return out
    target = sigma * sigma
    r = max(1, int((math.sqrt(4 * target + 1) - 1) / 2))  # largest r with 3 r(r+1)/3 <= target

    def variance(radius: int) -> float:
        return radius * (radius + 1) / 3

    n_large = min(range(4), key=lambda m: abs((3 - m) * variance(r) + m * variance(r + 1) - target))
    out = a
    for radius in [r] * (3 - n_large) + [r + 1] * n_large:
        out = box_blur(out, radius)
    return out


def window_filter(a: np.ndarray, size: int, reducer) -> np.ndarray:
    """Small square min/max filter; use dilate() for large radii."""
    p = size // 2
    return reducer(sliding_window_view(np.pad(a, p, mode="edge"), (size, size)), axis=(2, 3))


def dilate(mask: np.ndarray, r: int) -> np.ndarray:
    """Square binary dilation in O(N): any set pixel within r makes the box mean positive."""
    return box_blur(mask.astype(np.float32), r) > 1e-6


def polygon_mask(shape, points, feather_px: float) -> np.ndarray:
    img = Image.new("L", (shape[1], shape[0]), 0)
    ImageDraw.Draw(img).polygon([tuple(map(float, p)) for p in points], fill=255)
    mask = np.asarray(img, np.float32) / 255.0
    return np.clip(gaussian_blur(mask, feather_px / 2.0), 0, 1) if feather_px else mask


def resize(a: np.ndarray, shape, resample=Image.LANCZOS) -> np.ndarray:
    """Resize a float image or mask to (h, w)."""
    h, w = shape
    if a.shape[:2] == (h, w):
        return a.astype(np.float32)
    if a.ndim == 2:
        return np.asarray(Image.fromarray(a.astype(np.float32), "F").resize((w, h), resample), np.float32)
    return np.stack([resize(a[..., c], shape, resample) for c in range(a.shape[2])], axis=-1)


def splat(shape, xs: np.ndarray, ys: np.ndarray, rgb: np.ndarray) -> np.ndarray:
    """Deposit per-particle RGB energy at sub-pixel positions with bilinear weights.
    Total energy is conserved for particles fully inside the canvas."""
    h, w = shape
    x0 = np.floor(xs).astype(np.int64)
    y0 = np.floor(ys).astype(np.int64)
    fx = (xs - x0).astype(np.float32)
    fy = (ys - y0).astype(np.float32)
    idx, wts = [], []
    for dx, dy, wt in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)),
                       (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xi, yi = x0 + dx, y0 + dy
        ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
        idx.append((yi * w + xi)[ok])
        wts.append(wt[ok, None] * rgb[ok])
    idx = np.concatenate(idx)
    wts = np.concatenate(wts)
    out = np.empty((h * w, 3), np.float32)
    for c in range(3):
        out[:, c] = np.bincount(idx, weights=wts[:, c], minlength=h * w)
    return out.reshape(h, w, 3)


def sample(mask: np.ndarray, xs, ys) -> np.ndarray:
    h, w = mask.shape
    return mask[np.clip(np.round(ys).astype(int), 0, h - 1), np.clip(np.round(xs).astype(int), 0, w - 1)]


def _turn(o, a, b) -> float:
    """z-component of (a - o) x (b - o): positive for a counter-clockwise turn."""
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def convex_hull(points: np.ndarray) -> np.ndarray:
    """Andrew's monotone chain; returns hull vertices counter-clockwise."""
    pts = np.unique(points, axis=0)
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]

    def half(seq):
        out = []
        for q in seq:
            while len(out) >= 2 and _turn(out[-2], out[-1], q) <= 0:
                out.pop()
            out.append(q)
        return out[:-1]

    return np.array(half(pts) + half(pts[::-1]))


def emblem_matte(lum: np.ndarray, box) -> np.ndarray:
    """Matte for the triangular emblem inside box.

    The emblem is convex with dark inner facets, so its silhouette is the convex
    hull of its bright pixels; a luminance matte would cut the facets out. A 5x5
    erosion first removes stars that share the box. The hull of what remains is
    the emblem inset by 2 px, so it is grown back by 2.5 px; because erosion
    blunts acute vertices more than edges, the tips are recovered from a
    luminance matte limited to a slightly larger hull.
    """
    shape = lum.shape
    x0, y0, x1, y1 = box
    solid = window_filter((lum[y0:y1, x0:x1] > 60).astype(np.uint8), 5, np.min)
    ys, xs = np.nonzero(solid)
    hull = convex_hull(np.stack([xs + x0, ys + y0], 1).astype(np.float64))
    centre = hull.mean(axis=0)

    def grown(px):
        return centre + (hull - centre) * (1 + px / np.linalg.norm(hull - centre, axis=1, keepdims=True))

    body = polygon_mask(shape, grown(2.5), 1.0)
    tips = polygon_mask(shape, grown(6.0), 0) * (lum > 20)
    return np.clip(np.maximum(body, gaussian_blur(window_filter(tips.astype(np.float32), 3, np.max), 0.6)), 0, 1)


def glyph_matte(lum: np.ndarray, boxes, threshold: float = 14) -> np.ndarray:
    """Luminance matte for light glyphs on black, grown to keep anti-aliased edges."""
    hard = np.zeros(lum.shape, np.float32)
    for x0, y0, x1, y1 in boxes:
        hard[y0:y1, x0:x1] = lum[y0:y1, x0:x1] > threshold
    return np.clip(gaussian_blur(window_filter(hard, 5, np.max), 0.8), 0, 1)


def rotation_x(deg: float) -> np.ndarray:
    a = math.radians(deg)
    return np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]], np.float32)


def rotation_y(deg: float) -> np.ndarray:
    """Rotation about the vertical axis: the sphere's spin axis before tilt."""
    a = math.radians(deg)
    return np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]], np.float32)


def rotation_z(deg: float) -> np.ndarray:
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]], np.float32)


# --------------------------------------------------------------------------
# Scene: decomposition of the artwork into layers
# --------------------------------------------------------------------------

class Scene:
    """Static layers and particle catalogue on the master canvas, built once."""

    def __init__(self, config: dict):
        self.config = config
        width, height = config["source"]["canvas"]
        self.shape = (height, width)
        self.palette = {k: hex_rgb(v) for k, v in config["palette"].items()}
        brand, structure = config["brand"], config["structure"]
        self.sphere_centre = np.array(structure["sphere_centre"], np.float32)
        self.sphere_radius = float(structure["sphere_radius"])

        self.source = self._load_source(BRANDING_DIR / config["source"]["artwork"])
        lum = self.source.mean(axis=2)  # the artwork is near-neutral; perceptual weighting is unnecessary
        self.structure_mask = polygon_mask(self.shape, structure["zone_polygon"], structure["zone_feather_px"])

        self.brand_alpha, self.brand_rgb = self._brand_layer(lum, brand)
        self.text_alpha, self.text_rgb = self._text_layer(config["text"], brand)
        self.clearance = self._clearance(brand)

        self.plate = self._decompose(lum, config["particles"])
        self._compose_lockup()

        d = np.hypot(*np.meshgrid(np.arange(width) - self.sphere_centre[0], np.arange(height) - self.sphere_centre[1]))
        self.sphere_mask = (d < self.sphere_radius).astype(np.float32)

    # -- source ------------------------------------------------------------

    def _load_source(self, path: Path) -> np.ndarray:
        img = np.asarray(Image.open(path).convert("RGB"), np.float32)
        h, w = self.shape
        if img.shape[1] != w or img.shape[0] > h:
            raise ValueError(f"artwork {img.shape[1]}x{img.shape[0]} does not fit canvas {w}x{h}")
        return np.pad(img, ((0, h - img.shape[0]), (0, 0), (0, 0)))  # black rows at the bottom

    # -- brand and text ----------------------------------------------------

    def _brand_layer(self, lum: np.ndarray, brand: dict):
        """Alpha and colour of the emblem, wordmark and rule.

        By default these are the artwork's own pixels behind a shape-following
        matte. When brand.logo_override names an RGBA image (for example a
        rasterised vector master), that image is fitted into its box instead.
        """
        override = brand.get("logo_override")
        if override:
            logo = Image.open(BRANDING_DIR / override["image"]).convert("RGBA")
            x0, y0, x1, y1 = override["box"]
            k = min((x1 - x0) / logo.width, (y1 - y0) / logo.height)
            logo = logo.resize((round(logo.width * k), round(logo.height * k)), Image.LANCZOS)
            canvas = Image.new("RGBA", (self.shape[1], self.shape[0]), (0, 0, 0, 0))
            canvas.paste(logo, (x0 + ((x1 - x0) - logo.width) // 2, y0 + ((y1 - y0) - logo.height) // 2))
            rgba = np.asarray(canvas, np.float32)
            alpha = rgba[..., 3] / 255.0
            rule = glyph_matte(lum, [brand["rule_box"]])
            return np.maximum(alpha, rule), np.where(alpha[..., None] > 0, rgba[..., :3], self.source)
        alpha = np.maximum(emblem_matte(lum, brand["emblem_box"]),
                           glyph_matte(lum, [brand["wordmark_box"], brand["rule_box"]]))
        return alpha, self.source

    def _text_layer(self, text: dict, brand: dict):
        """Descriptor and punchline as coverage alpha plus premultiplied colour."""
        size = (self.shape[1], self.shape[0])
        colour_img = Image.new("RGB", size)
        alpha_img = Image.new("L", size)
        draw_c, draw_a = ImageDraw.Draw(colour_img), ImageDraw.Draw(alpha_img)
        font_path = str(BRANDING_DIR / text["font"])
        rule_x0, _, rule_x1, _ = brand["rule_box"]
        rule_x0, rule_x1 = rule_x0 + text["rule_inset_px"], rule_x1 - text["rule_inset_px"]

        def put(xy, s, font, colour, **kw):
            draw_c.text(xy, s, font=font, fill=tuple(int(v) for v in self.palette[colour]), anchor="ls", **kw)
            draw_a.text(xy, s, font=font, fill=255, anchor="ls", **kw)

        desc = text["descriptor"]
        font = ImageFont.truetype(font_path, desc["size_px"])
        feats = ["case"]  # OpenType case-sensitive forms centre the middot on the capitals
        glyphs = list(desc["text"])
        advances = [font.getlength(g, features=feats) for g in glyphs]
        # Tracking is solved so that the spaced capitals span exactly the rule.
        tracking = (rule_x1 - rule_x0 - sum(advances)) / (len(glyphs) - 1)
        x = rule_x0
        for glyph, adv in zip(glyphs, advances):
            put((x, desc["baseline_y"]), glyph, font, desc["colour"], features=feats)
            x += adv + tracking
        self.descriptor_tracking_em = tracking / desc["size_px"]

        punch = text["punchline"]
        font = ImageFont.truetype(font_path, punch["size_px"])
        accent = punch["accent_text"]
        if not punch["text"].endswith(accent):
            raise ValueError("punchline.accent_text must be the end of punchline.text")
        lead = punch["text"][: len(punch["text"]) - len(accent)]
        extra = punch["tracking_em"] * punch["size_px"]

        def width(s):
            return sum(font.getlength(ch) for ch in s) + extra * len(s)

        x = (rule_x0 + rule_x1) / 2 - (width(punch["text"]) - extra) / 2
        for part, colour in ((lead, punch["colour"]), (accent, punch["accent_colour"])):
            for ch in part:
                put((x, punch["baseline_y"]), ch, font, colour)
                x += font.getlength(ch) + extra

        alpha = np.asarray(alpha_img, np.float32) / 255.0
        return alpha, np.asarray(colour_img, np.float32)

    def _clearance(self, brand: dict) -> np.ndarray:
        """Where moving light is suppressed: a halo that follows the letterforms
        rather than a rectangle, so the field reaches close to the identity."""
        lettering = np.maximum(self.brand_alpha, self.text_alpha) > 0.05
        halo = dilate(lettering, brand["clearance_px"]).astype(np.float32)
        return np.clip(gaussian_blur(halo, brand["clearance_feather_px"] / 2) * 1.15, 0, 1)

    # -- particles and plate ------------------------------------------------

    def _decompose(self, lum: np.ndarray, params: dict) -> np.ndarray:
        src = self.source
        # Local background: a 5x5 minimum removes points, the blur smooths the floor.
        floor = gaussian_blur(window_filter(lum, 5, np.min), params["background_radius_px"])
        detail = np.clip(lum - floor, 0, None)
        self.cleanup_mask = self._artifact_mask(floor)

        # Strict 3x3 local maxima; a tiny positional ramp breaks ties on flat plateaus.
        ramp = np.arange(detail.size, dtype=np.float64).reshape(detail.shape) * 1e-10
        tie_broken = detail + ramp
        peaks = (tie_broken == window_filter(tie_broken, 3, np.max)) & (detail > params["detect_threshold"])
        ys, xs = np.nonzero(peaks)

        neighbourhood = sliding_window_view(np.pad(detail, 1), (3, 3))[ys, xs]
        energy = neighbourhood.sum(axis=(1, 2))
        offsets = np.array([-1.0, 0.0, 1.0], np.float32)
        cx = xs + (neighbourhood.sum(axis=1) @ offsets) / energy
        cy = ys + (neighbourhood.sum(axis=2) @ offsets) / energy

        rgb_nb = sliding_window_view(np.pad(src, ((1, 1), (1, 1), (0, 0)), mode="edge"), (3, 3), axis=(0, 1))[ys, xs]
        rgb_mean = rgb_nb.mean(axis=(2, 3))
        tint = np.clip(rgb_mean / np.maximum(rgb_mean.mean(axis=1, keepdims=True), 1e-3), 0.6, 1.4)

        brand = self.config["brand"]
        discard = self.brand_alpha[ys, xs] > 0.05
        for x0, y0, x1, y1 in brand["retired_text_boxes"] + brand["artifact_boxes"]:
            discard |= (xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1)
        in_structure = self.structure_mask[ys, xs] >= 0.5
        in_cleanup = self.cleanup_mask[ys, xs] > 0.3
        near_brand = self.clearance[ys, xs] > 0.6
        is_glint = detail[ys, xs] > params["glint_threshold"]

        # Mobile particles are lifted out of the plate and re-rendered every frame.
        # Structure (hand, sphere), glint stars and anything beside the lettering
        # stay drawn in the plate; their luminance is modulated, never their geometry.
        mobile = ~discard & ~in_structure & ~near_brand & (~is_glint | in_cleanup)
        anchored = ~discard & ~mobile & ~in_cleanup

        self.mobile = {"x": cx[mobile], "y": cy[mobile], "energy": energy[mobile], "tint": tint[mobile]}
        self.anchored = {"x": cx[anchored], "y": cy[anchored], "energy": energy[anchored],
                         "tint": tint[anchored], "glint": is_glint[anchored]}
        self.synthetic_count = self._fill_card(cx[~discard & ~in_structure], cy[~discard & ~in_structure])

        lifted = np.zeros(self.shape, np.float32)
        lifted[ys[mobile], xs[mobile]] = 1.0
        lifted = window_filter(lifted, 5, np.max) > 0
        plate = np.where(lifted[..., None], floor[..., None], src)

        dark = float(np.percentile(lum, 20))
        plate = plate * (1 - self.cleanup_mask[..., None]) + dark * self.cleanup_mask[..., None]
        for x0, y0, x1, y1 in brand["retired_text_boxes"] + brand["artifact_boxes"]:
            plate[y0:y1, x0:x1] = dark
        return plate

    def _artifact_mask(self, floor: np.ndarray) -> np.ndarray:
        """Locate the editing smudge: smooth grey background where the artwork is
        otherwise black, inside a configured region and away from the hand and
        sphere. Brand pixels are restored afterwards through their matte."""
        brand = self.config["brand"]
        x0, y0, x1, y1 = brand["cleanup_region"]
        region = np.zeros(self.shape, bool)
        region[y0:y1, x0:x1] = True
        smudge = (gaussian_blur(floor, 6) > brand["cleanup_floor_threshold"]) & region
        smudge &= self.structure_mask < 0.2
        grown = window_filter(smudge.astype(np.float32), 9, np.max)
        return np.clip(gaussian_blur(grown, brand["cleanup_feather_px"] / 2), 0, 1) * region

    def _fill_card(self, star_x: np.ndarray, star_y: np.ndarray) -> int:
        """Synthesise particles where the source has a dark card behind the lockup.

        Star density outside the card is estimated by normalised convolution
        (blurred counts divided by blurred validity) and extrapolated inside it.
        The shortfall is drawn by rejection sampling, with energies taken from
        real particles in a ring around the card. They join the mobile catalogue.
        """
        fill = self.config["brand"]["card_fill"]
        x0, y0, x1, y1 = fill["region"]
        rng = np.random.default_rng([self.config["seed"], 1])
        counts = np.zeros(self.shape, np.float32)
        np.add.at(counts, (np.round(star_y).astype(int).clip(0, self.shape[0] - 1),
                           np.round(star_x).astype(int).clip(0, self.shape[1] - 1)), 1.0)
        valid = np.ones(self.shape, np.float32)
        valid[y0:y1, x0:x1] = 0
        valid *= self.structure_mask < 0.2
        sigma = fill["density_sigma_px"]
        density = gaussian_blur(counts * valid, sigma) / np.maximum(gaussian_blur(valid, sigma), 1e-3)
        inside = density[y0:y1, x0:x1] * fill["density_scale"]
        in_card = (star_x >= x0) & (star_x < x1) & (star_y >= y0) & (star_y < y1)
        n_add = int(max(inside.sum() - in_card.sum(), 0))
        if n_add == 0:
            return 0
        cand = rng.random((n_add * 6, 2)) * [x1 - x0, y1 - y0]
        keep = rng.random(len(cand)) < inside[cand[:, 1].astype(int), cand[:, 0].astype(int)] / inside.max()
        pts = cand[keep][:n_add] + [x0, y0]

        mx, my = self.mobile["x"], self.mobile["y"]
        ring = (mx > x0 - 80) & (mx < x1 + 80) & (my > y0 - 80) & (my < y1 + 80) & ~((mx >= x0) & (mx < x1) & (my >= y0) & (my < y1))
        energies = rng.choice(self.mobile["energy"][ring], len(pts))
        for key, extra in (("x", pts[:, 0]), ("y", pts[:, 1]), ("energy", energies),
                           ("tint", np.ones((len(pts), 3), np.float32))):
            self.mobile[key] = np.concatenate([self.mobile[key], extra])
        return len(pts)

    def _compose_lockup(self) -> None:
        """Final lockup colour and the alpha with which it covers each frame."""
        a = self.brand_alpha[..., None]
        base = self.plate * (1 - a) + self.brand_rgb * a
        t = self.text_alpha[..., None]
        self.lockup_rgb = base * (1 - t) + self.text_rgb
        # Text alpha is grown by a pixel so its anti-aliased edges are also fixed.
        self.lockup_alpha = np.maximum(self.brand_alpha, gaussian_blur(window_filter(self.text_alpha, 3, np.max), 0.5))[..., None]


# --------------------------------------------------------------------------
# Flow field and trajectories
# --------------------------------------------------------------------------

class FlowField:
    """Band-following flow with divergence-free (curl) perturbation.

    Curl noise: for a scalar stream function psi(x, y), the field
    (d psi/dy, -d psi/dx) has zero divergence, so tracers neither bunch up nor
    thin out artificially. psi is a short sum of plane waves, which keeps it
    smooth, deterministic and cheap to differentiate analytically.
    """

    def __init__(self, scene: Scene, params: dict, rng: np.random.Generator):
        self.scene = scene
        self.params = params
        p = np.array(params["band_curve"], np.float32)
        t = np.linspace(0, 1, 129, dtype=np.float32)[:, None]
        self.band_points = (1 - t) ** 2 * p[0] + 2 * (1 - t) * t * p[1] + t ** 2 * p[2]
        tangent = 2 * (1 - t) * (p[1] - p[0]) + 2 * t * (p[2] - p[1])
        self.band_tangent = tangent / np.linalg.norm(tangent, axis=1, keepdims=True)

        n = params["curl_terms"]
        angles = rng.uniform(0, 2 * np.pi, n)
        wavelengths = params["curl_wavelength_px"] * rng.uniform(0.6, 1.4, n)
        self.k = np.stack([np.cos(angles), np.sin(angles)], 1) * (2 * np.pi / wavelengths)[:, None]
        self.phase = rng.uniform(0, 2 * np.pi, n)
        self.amp = (wavelengths / (2 * np.pi)) / n  # each term's gradient magnitude ~1/n

        x0, y0, x1, y1 = scene.config["brand"]["card_fill"]["region"]
        self.brand_centre = np.array([(x0 + x1) / 2, (y0 + y1) / 2], np.float32)
        self.brand_axes = np.array([(x1 - x0) / 2, (y1 - y0) / 2], np.float32)

    def band(self, pts: np.ndarray) -> np.ndarray:
        d = ((pts[:, None, :] - self.band_points[None]) ** 2).sum(-1)
        return self.band_tangent[np.argmin(d, axis=1)]

    def curl(self, pts: np.ndarray) -> np.ndarray:
        arg = pts @ self.k.T + self.phase
        dpsi = np.cos(arg) * self.amp
        return np.stack([dpsi @ self.k[:, 1], -(dpsi @ self.k[:, 0])], axis=1)

    def drift_direction(self, pts: np.ndarray) -> np.ndarray:
        v = self.band(pts) + self.params["curl_amplitude"] * self.curl(pts)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6)

    def velocity(self, pts: np.ndarray, *, swirl: float, attraction: float,
                 curl_gain=1.0, curl_shift=0.0) -> np.ndarray:
        """Unit-speed direction: band flow far away, a spiral near the sphere.

        curl_gain and curl_shift may be per-tracer arrays; shifting where each
        tracer samples the noise gives neighbouring paths different curvature.
        """
        c, r_s = self.scene.sphere_centre, self.scene.sphere_radius
        rel = pts - c
        r = np.maximum(np.linalg.norm(rel, axis=1, keepdims=True), 1e-3)
        radial_in = -rel / r
        tangential = np.concatenate([rel[:, 1:2], -rel[:, 0:1]], axis=1) / r  # clockwise on screen
        near = np.exp(-(r / (2.8 * r_s)) ** 2)
        gain = np.reshape(curl_gain, (-1, 1)) if np.ndim(curl_gain) else curl_gain
        far_flow = self.band(pts) + self.params["curl_amplitude"] * gain * self.curl(pts + curl_shift)
        v = (1 - near) * far_flow + near * (swirl * tangential + attraction * radial_in) + 0.25 * attraction * radial_in
        v = self._deflect_from_brand(pts, v)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6)

    def _deflect_from_brand(self, pts: np.ndarray, v: np.ndarray) -> np.ndarray:
        """Remove the velocity component heading into an ellipse around the lockup,
        so trajectories slide around the identity instead of passing behind it."""
        margin = self.params["brand_deflection_px"] / self.brand_axes.min()
        e = np.linalg.norm((pts - self.brand_centre) / self.brand_axes, axis=1, keepdims=True)
        normal = (pts - self.brand_centre) / self.brand_axes ** 2
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-6)
        influence = np.clip((1 + margin - e) / margin, 0, 1)
        inward = np.minimum((v * normal).sum(1, keepdims=True), 0)
        return v - inward * normal * influence + normal * np.clip(1 - e, 0, 1) * 2


def trace_lines(flow: FlowField, seeds: np.ndarray, *, step: float, max_steps: int, min_length: float,
                samples: int, **velocity_kw):
    """Integrate trajectories with the RK2 midpoint rule and resample each to
    equal arc-length spacing. Returns (lines, indices of the seeds kept)."""
    h, w = flow.scene.shape
    pos = seeds.astype(np.float32).copy()
    alive = np.ones(len(pos), bool)
    history, alive_hist = [pos.copy()], [alive.copy()]
    for _ in range(max_steps):
        mid = pos + 0.5 * step * flow.velocity(pos, **velocity_kw)
        nxt = pos + step * flow.velocity(mid, **velocity_kw)
        r = np.linalg.norm(nxt - flow.scene.sphere_centre, axis=1)
        outside = (nxt[:, 0] < -40) | (nxt[:, 0] > w + 40) | (nxt[:, 1] < -40) | (nxt[:, 1] > h + 40)
        alive &= ~outside & (r > flow.scene.sphere_radius * 1.02)
        pos = np.where(alive[:, None], nxt, pos)
        history.append(pos.copy())
        alive_hist.append(alive.copy())
        if not alive.any():
            break
    history, alive_hist = np.stack(history, 1), np.stack(alive_hist, 1)
    lines, kept = [], []
    for i in range(len(seeds)):
        pts = history[i, alive_hist[i]]
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        length = seg.sum()
        if len(pts) < 4 or length < min_length:
            continue
        arc = np.concatenate([[0], np.cumsum(seg)])
        target = np.linspace(0, length, samples)
        lines.append(np.stack([np.interp(target, arc, pts[:, 0]), np.interp(target, arc, pts[:, 1])], 1))
        kept.append(i)
    return lines, np.array(kept, int)


def lookup(table: np.ndarray, line_idx: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Linear interpolation of per-sample vectors along equal-arc-length lines, u in [0, 1]."""
    m = table.shape[1] - 1
    f = np.clip(u, 0, 1) * m
    i0 = np.minimum(np.floor(f).astype(int), m - 1)
    t = (f - i0)[:, None]
    return table[line_idx, i0] * (1 - t) + table[line_idx, i0 + 1] * t


# --------------------------------------------------------------------------
# Motion layers. Each returns an RGB energy image (master canvas) for phase p.
# --------------------------------------------------------------------------

class FieldDrift:
    """The artwork's background particles drifting along the band.

    Seamless looping uses two staggered copies of every particle. Copy A sits at
    offset (u - 0.5) * D with weight sin^2(pi u); copy B at the half-cycle offset
    with weight cos^2(pi u). The weights always sum to one, so total brightness
    is conserved while each copy fades in, travels distance D and fades out.
    """

    def __init__(self, scene: Scene, flow: FlowField, params: dict, rng: np.random.Generator):
        m = scene.mobile
        self.scene = scene
        self.x, self.y, self.energy = m["x"], m["y"], m["energy"]
        n = len(self.x)
        rank = np.argsort(np.argsort(self.energy)) / max(n - 1, 1)
        depth = 0.6 * rank + 0.4 * rng.random(n)  # brighter points read as nearer and drift faster
        calm = 1 - sample(scene.structure_mask, self.x, self.y)
        travel = params["drift_px"] * (0.35 + 0.65 * depth) * calm
        self.travel = flow.drift_direction(np.stack([self.x, self.y], 1)) * travel[:, None]
        self.u0 = rng.random(n)
        self.twinkle = params["twinkle"] * rng.uniform(0.3, 1.0, n)
        self.twinkle_k = rng.integers(1, 3, n)
        self.twinkle_phase = rng.random(n)
        tint = m["tint"].copy()
        tint[rng.random(n) < params["icy_fraction"]] = scene.palette["icy_blue"] / scene.palette["icy_blue"].mean()
        self.tint = tint

    def render(self, p: float) -> np.ndarray:
        u = (self.u0 + p) % 1.0
        offsets = (u - 0.5, (u + 0.5) % 1.0 - 0.5)
        weights = (np.sin(np.pi * u) ** 2, np.cos(np.pi * u) ** 2)
        e = self.energy * (1 + self.twinkle * np.sin(2 * np.pi * (self.twinkle_k * p + self.twinkle_phase)))
        xs = np.concatenate([self.x + self.travel[:, 0] * o for o in offsets])
        ys = np.concatenate([self.y + self.travel[:, 1] * o for o in offsets])
        rgb = np.concatenate([(e * w)[:, None] * self.tint for w in weights])
        return splat(self.scene.shape, xs, ys, rgb)


class AnchoredTwinkle:
    """Zero-mean luminance modulation of particles that stay drawn in the plate
    (hand, sphere, glint stars). Geometry is untouched, so the hand cannot distort."""

    def __init__(self, scene: Scene, params: dict, rng: np.random.Generator):
        a = scene.anchored
        self.scene = scene
        self.x, self.y, self.tint = a["x"], a["y"], a["tint"]
        n = len(self.x)
        self.amp = a["energy"] * params["structure_twinkle"] * np.where(a["glint"], 0.6, 1.0) * rng.uniform(0.3, 1.0, n)
        self.k = rng.integers(1, 3, n)
        self.phase = rng.random(n)

    def render(self, p: float) -> np.ndarray:
        e = self.amp * np.sin(2 * np.pi * (self.k * p + self.phase))
        return splat(self.scene.shape, self.x, self.y, e[:, None] * self.tint)


class SphereShell:
    """Faint points on the sphere surface rotating about a tilted axis.

    The point set has n-fold symmetry about the spin axis, so rotating it by
    2*pi*k/n over one loop maps the set onto itself: the loop is seamless while
    the rotation stays slow (45 degrees per loop for n = 8, k = 1).
    """

    def __init__(self, scene: Scene, params: dict, rng: np.random.Generator):
        self.scene = scene
        n_fold = params["symmetry"]
        base = rng.normal(size=(params["count"] // n_fold, 3)).astype(np.float32)
        base /= np.linalg.norm(base, axis=1, keepdims=True)
        self.points = np.concatenate([base @ rotation_y(360.0 * j / n_fold).T for j in range(n_fold)])
        self.step_deg = 360.0 * params["turns_per_loop"] / n_fold
        self.tilt = rotation_x(params["axis_tilt_deg"])
        self.brightness = params["brightness"]

    def render(self, p: float) -> np.ndarray:
        c, r = self.scene.sphere_centre, self.scene.sphere_radius * 0.97
        pts = self.points @ rotation_y(self.step_deg * p).T @ self.tilt.T
        e = self.brightness * (0.15 + 0.85 * ((pts[:, 2] + 1) / 2) ** 1.6)  # far side dimmer
        return splat(self.scene.shape, c[0] + r * pts[:, 0], c[1] - r * pts[:, 1], np.repeat(e[:, None], 3, 1))


class InternalCirculation:
    """Particles inside the sphere on closed poloidal loops, rising through the
    core and returning near the surface (the streamline pattern of a spherical
    vortex), while the loops also turn once about the tilted spin axis.

    Each particle completes whole circuits per loop, so the motion is periodic.
    """

    def __init__(self, scene: Scene, params: dict, rng: np.random.Generator):
        self.scene = scene
        n = params["count"]
        self.rho0 = rng.uniform(0.3, 0.55, n)
        self.z0 = rng.uniform(-0.12, 0.12, n)
        self.a = rng.uniform(0.12, 0.3, n)
        self.azimuth = rng.uniform(0, 2 * np.pi, n)
        self.phase = rng.random(n)
        self.turns = params["turns_per_loop"]
        self.tilt = rotation_x(params["axis_tilt_deg"])
        self.brightness = params["brightness"] * rng.uniform(0.4, 1.0, n)

    def render(self, p: float) -> np.ndarray:
        c, r = self.scene.sphere_centre, self.scene.sphere_radius
        theta = 2 * np.pi * (p + self.phase)
        rho = self.rho0 + self.a * np.cos(theta)
        height = self.z0 + self.a * np.sin(theta)
        az = self.azimuth + 2 * np.pi * self.turns * p
        body = np.stack([rho * np.cos(az), height, rho * np.sin(az)], 1)
        body *= np.minimum(1.0, 0.9 / np.linalg.norm(body, axis=1, keepdims=True))  # stay inside the sphere
        pts = body @ self.tilt.T
        e = self.brightness * (0.35 + 0.65 * (pts[:, 2] + 1) / 2)
        return splat(self.scene.shape, c[0] + r * pts[:, 0], c[1] - r * pts[:, 1], np.repeat(e[:, None], 3, 1))


class Orbits:
    """A few particles on inclined circular orbits with short trailing tails.
    Particles are evenly spaced, so advancing one spacing per loop is seamless."""

    def __init__(self, scene: Scene, rings: list[dict], rng: np.random.Generator):
        self.scene = scene
        self.rings = [dict(r, offset=rng.random()) for r in rings]

    def render(self, p: float) -> np.ndarray:
        c, r_s = self.scene.sphere_centre, self.scene.sphere_radius
        xs, ys, es = [], [], []
        for ring in self.rings:
            k = ring["particles"]
            base = 2 * np.pi * (np.arange(k) / k + (ring["laps_per_loop"] / k) * p + ring["offset"])
            trail = np.arange(ring["trail"])
            theta = (base[:, None] - 0.045 * trail[None]).ravel()
            fade = np.tile((1 - trail / ring["trail"]) ** 1.8, k)
            local = np.stack([np.cos(theta), np.zeros_like(theta), np.sin(theta)], 1) * r_s * ring["radius_factor"]
            world = local @ rotation_x(ring["inclination_deg"]).T @ rotation_z(ring["tilt_deg"]).T
            behind = (world[:, 2] < 0) & (np.hypot(world[:, 0], world[:, 1]) < r_s)
            xs.append(c[0] + world[:, 0])
            ys.append(c[1] - world[:, 1])
            es.append(ring["brightness"] * fade * np.where(behind, 0.25, 1.0))
        e = np.concatenate(es)
        return splat(self.scene.shape, np.concatenate(xs), np.concatenate(ys), np.repeat(e[:, None], 3, 1))


class Continuum:
    """Trajectories from the wider field, around the identity, through the hand
    and into the sphere.

    Every path is traced with its own curl gain and noise offset, so neighbours
    diverge instead of running parallel. Each particle has a depth that scales
    its speed, brightness, trail and scatter from the centre-line; it accelerates
    and decelerates along its path, and a transverse wave that is periodic in the
    loop phase makes the ribbons undulate. Particles live for exactly one loop and
    fade at both ends of their life, which is what makes the loop seamless.
    """

    def __init__(self, scene: Scene, flow: FlowField, params: dict, rng: np.random.Generator):
        self.scene, self.params = scene, params
        h, w = scene.shape
        n_seed = params["lines"] * 5
        kind = rng.random(n_seed)
        left, top = kind < 0.4, (kind >= 0.4) & (kind < 0.75)
        inner = ~left & ~top
        seeds = np.empty((n_seed, 2), np.float32)
        seeds[left] = np.stack([rng.uniform(-20, 40, left.sum()), rng.uniform(0, 0.9 * h, left.sum())], 1)
        seeds[top] = np.stack([rng.uniform(0, 0.6 * w, top.sum()), rng.uniform(-20, 10, top.sum())], 1)
        seeds[inner] = np.stack([rng.uniform(40, 0.45 * w, inner.sum()), rng.uniform(20, 0.95 * h, inner.sum())], 1)
        gain = rng.uniform(*params["curl_gain_range"], n_seed)
        shift = rng.uniform(-500, 500, (n_seed, 2)).astype(np.float32)
        lines, _ = trace_lines(flow, seeds, step=params["step_px"], max_steps=params["max_steps"],
                               min_length=params["min_length_px"], samples=320, swirl=params["swirl"],
                               attraction=params["attraction"], curl_gain=gain, curl_shift=shift)

        # Most paths end in the sphere; the rest pass the hand and leave the frame.
        c, r_s = scene.sphere_centre, scene.sphere_radius
        reaches = np.array([np.linalg.norm(ln[-1] - c) < 1.3 * r_s for ln in lines])
        n_reach = round(params["lines"] * params["reach_sphere_fraction"])
        chosen = list(np.flatnonzero(reaches)[:n_reach])
        chosen += list(np.flatnonzero(~reaches)[: params["lines"] - len(chosen)])
        self.lines = np.stack([lines[i] for i in chosen])
        tangent = np.gradient(self.lines, axis=1)
        tangent /= np.maximum(np.linalg.norm(tangent, axis=2, keepdims=True), 1e-6)
        self.normals = np.stack([-tangent[..., 1], tangent[..., 0]], axis=2)
        length = np.linalg.norm(np.diff(self.lines, axis=1), axis=2).sum(1)

        n_lines = len(self.lines)
        per_line = np.maximum(3, np.round(params["particles_per_line"]
                                          * rng.lognormal(0, params["density_spread"], n_lines))).astype(int)
        self.line_idx = np.repeat(np.arange(n_lines), per_line)
        n = len(self.line_idx)
        depth = rng.random(n)
        travel = params["travel_px"] * (0.5 + depth) * rng.lognormal(0, 0.2, n)
        self.span = np.minimum(travel / length[self.line_idx], 0.85)
        self.u_start = rng.random(n) * (1 - self.span)
        self.accel = rng.uniform(-0.6, 0.6, n)
        self.life_phase = rng.random(n)
        self.scatter = rng.normal(0, 1, n) * params["scatter_px"] * (0.5 + depth)
        self.wave = params["wave_px"] * (0.4 + depth) * rng.uniform(0.5, 1.0, n)
        self.line_phase = rng.random(n_lines)
        self.bright = params["brightness"] * (0.3 + 0.7 * depth) * rng.lognormal(0, 0.3, n)

        reach_lines = np.arange(min(len(chosen), n_reach))
        self.pulse_lines = rng.choice(reach_lines, size=min(params["pulses"], len(reach_lines)), replace=False)
        self.pulse_phase = rng.random(len(self.pulse_lines))
        self.icy = scene.palette["icy_blue"] / scene.palette["icy_blue"].max()

    def _positions(self, line_idx, u, lateral):
        return lookup(self.lines, line_idx, u) + lookup(self.normals, line_idx, u) * lateral[:, None]

    def render(self, p: float) -> np.ndarray:
        prm = self.params
        life = (self.life_phase + p) % 1.0
        # progress = life + a sin(2 pi life) / (2 pi) is monotonic for |a| < 1:
        # particles ease in and out at individual rates but never reverse.
        progress = life + self.accel * np.sin(2 * np.pi * life) / (2 * np.pi)
        u = self.u_start + self.span * progress
        e = self.bright * np.sin(np.pi * life) ** 0.7

        trail = np.arange(prm["trail"])
        uu = (u[:, None] - self.span[:, None] * 0.012 * trail[None]).ravel()
        ee = (e[:, None] * (1 - trail / prm["trail"])[None] ** 1.5).ravel()
        idx = np.repeat(self.line_idx, len(trail))
        wave = np.repeat(self.wave, len(trail)) * np.sin(
            2 * np.pi * (p + self.line_phase[idx] + prm["wave_cycles"] * uu))
        pts = self._positions(idx, uu, np.repeat(self.scatter, len(trail)) + wave)
        rgb = np.repeat(ee[:, None], 3, 1)

        # Pulses: a short icy packet that traverses its whole path once per loop.
        offsets = np.linspace(-1, 1, 11)
        centre = (self.pulse_phase[:, None] + p) % 1.0
        pu = (centre + offsets[None] * prm["pulse_width"]).ravel()
        pe = (np.exp(-2.5 * offsets ** 2)[None] * np.sin(np.pi * centre) ** 0.5 * prm["pulse_brightness"]).ravel()
        valid = (pu > 0) & (pu < 1)
        pidx = np.repeat(self.pulse_lines, len(offsets))[valid]
        ppts = self._positions(pidx, pu[valid], np.zeros(valid.sum()))
        pts = np.concatenate([pts, ppts])
        rgb = np.concatenate([rgb, pe[valid, None] * self.icy[None]])
        return splat(self.scene.shape, pts[:, 0], pts[:, 1], rgb)


# --------------------------------------------------------------------------
# Banner: composition of the layers
# --------------------------------------------------------------------------

class Banner:
    """Composites all layers. Frames are rendered on the master canvas and
    resampled only on output, so every profile shows the same image."""

    def __init__(self, config: dict):
        self.config = config
        rng = np.random.default_rng(config["seed"])
        self.scene = Scene(config)
        flow = FlowField(self.scene, config["flow"], rng)
        self.field = FieldDrift(self.scene, flow, {**config["field"], "icy_fraction": config["particles"]["icy_fraction"]}, rng)
        self.anchored = AnchoredTwinkle(self.scene, config["field"], rng)
        self.sphere_layers = [SphereShell(self.scene, config["sphere_shell"], rng),
                              InternalCirculation(self.scene, config["internal_circulation"], rng),
                              Orbits(self.scene, config["orbits"], rng)]
        self.continuum = Continuum(self.scene, flow, config["continuum"], rng)
        self.softness = config["particles"]["point_softness_px"]
        self.halo = config["particles"]["halo"]
        loop = config["loop"]
        self.frame_count = int(round(loop["duration_s"] * loop["fps"]))

    def render_frame(self, index: int) -> np.ndarray:
        """Master-resolution float frame at loop position index / frame_count."""
        sc = self.scene
        p = (index % self.frame_count) / self.frame_count
        moving = self.field.render(p) + self.continuum.render(p)
        for layer in self.sphere_layers:
            moving += layer.render(p)
        moving = gaussian_blur(moving, self.softness)
        # A faint halo, computed at quarter size, gives moving light some depth.
        small = (sc.shape[0] // 4, sc.shape[1] // 4)
        halo = resize(gaussian_blur(resize(moving, small, Image.BILINEAR), 1.5), sc.shape, Image.BILINEAR)
        frame = sc.plate + (moving + self.halo * halo + gaussian_blur(self.anchored.render(p), self.softness)) \
            * (1 - sc.clearance[..., None])
        return frame * (1 - sc.lockup_alpha) + sc.lockup_rgb * sc.lockup_alpha


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

def output_shape(config: dict, profile: dict) -> tuple[int, int]:
    w, h = config["source"]["canvas"]
    return round(h * profile["scale"]), round(w * profile["scale"])


def to_output(frame: np.ndarray, shape) -> np.ndarray:
    img = Image.fromarray(np.clip(frame + 0.5, 0, 255).astype(np.uint8), "RGB")
    if (img.height, img.width) != tuple(shape):
        img = img.resize((shape[1], shape[0]), Image.LANCZOS)
    return np.asarray(img)


def temporal_deadband(frames: list[np.ndarray], threshold: int) -> list[np.ndarray]:
    """Hold a pixel at its previous value unless it changes by more than threshold.

    GIF stores pixels unchanged since the previous frame as transparency, which
    compresses well, but faint sub-threshold flicker in dark areas defeats that.
    The reference is warmed up over one full pass, so the held values at the
    loop seam are consistent with those at the start.
    """
    if threshold <= 0:
        return frames
    ref = frames[-1].astype(np.int16)
    out = []
    for pass_index in range(2):
        for f in frames:
            changed = np.abs(f.astype(np.int16) - ref).max(axis=2) > threshold
            ref[changed] = f[changed]
            if pass_index:
                out.append(ref.astype(np.uint8))
    return out


def ffmpeg_path() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise SystemExit("ffmpeg is required for encoding and was not found on PATH")
    return path


def encode_gif(frames, fps: float, path: Path, *, colours: int, dither: str, bayer_scale: int) -> None:
    """One palette generated from all frames, then ordered dithering per frame."""
    h, w = frames[0].shape[:2]
    dither_opt = f"bayer:bayer_scale={bayer_scale}" if dither == "bayer" else dither
    graph = (f"[0:v]split[a][b];[a]palettegen=max_colors={colours}:stats_mode=full[p];"
             f"[b][p]paletteuse=dither={dither_opt}:diff_mode=rectangle")
    cmd = [ffmpeg_path(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
           "-r", str(fps), "-i", "-", "-filter_complex", graph, "-loop", "0", str(path)]
    subprocess.run(cmd, input=b"".join(f.tobytes() for f in frames), check=True)


def encode_mp4(frames, fps: float, path: Path, crf: int) -> None:
    """H.264 master for review and archiving; not used by the README."""
    h, w = frames[0].shape[:2]
    cmd = [ffmpeg_path(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
           "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
    subprocess.run(cmd, input=b"".join(f.tobytes() for f in frames), check=True)


def load_config(path: Path = DEFAULT_CONFIG) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def apply_override(config: dict, assignment: str) -> None:
    """Apply 'a.b.c=JSON' to the nested config, e.g. continuum.lines=20."""
    key, _, raw = assignment.partition("=")
    if not raw:
        raise SystemExit(f"--set expects key=value, got {assignment!r}")
    node = config
    *parents, leaf = key.split(".")
    for part in parents:
        node = node[int(part)] if isinstance(node, list) else node[part]
    if isinstance(node, dict) and leaf not in node:
        raise SystemExit(f"unknown config key {key!r}")
    value = json.loads(raw)
    if isinstance(node, list):
        node[int(leaf)] = value
    else:
        node[leaf] = value


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render the animated Aarivyn banner.")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--profile", default="github", help="output profile in config['output']")
    ap.add_argument("--gif", type=Path, help="write the animated GIF here")
    ap.add_argument("--mp4", type=Path, help="write an H.264 version here")
    ap.add_argument("--still", type=Path, help="write one frame as PNG here")
    ap.add_argument("--still-frame", type=int, default=0)
    ap.add_argument("--frames-dir", type=Path, help="also write every output frame as PNG")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--duration", type=float, help="loop length in seconds")
    ap.add_argument("--fps", type=float)
    ap.add_argument("--write-config", type=Path, help="write the effective configuration (after overrides) here")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=JSON",
                    help="override any config value, e.g. --set continuum.lines=20 (repeatable)")
    args = ap.parse_args(argv)

    config = load_config(args.config)
    if args.seed is not None:
        config["seed"] = args.seed
    if args.duration is not None:
        config["loop"]["duration_s"] = args.duration
    if args.fps is not None:
        config["loop"]["fps"] = args.fps
    for assignment in args.set:
        apply_override(config, assignment)
    if args.write_config:
        args.write_config.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    profile = config["output"][args.profile]
    shape = output_shape(config, profile)

    started = time.perf_counter()
    banner = Banner(config)
    sc = banner.scene
    print(f"profile {args.profile}: {shape[1]}x{shape[0]}, {banner.frame_count} frames at {config['loop']['fps']} fps, "
          f"seed {config['seed']}; particles: {len(banner.field.x)} drifting ({sc.synthetic_count} synthesised), "
          f"{len(banner.anchored.x)} anchored, {len(banner.continuum.line_idx)} on {len(banner.continuum.lines)} "
          f"trajectories", file=sys.stderr)

    if args.still:
        Image.fromarray(to_output(banner.render_frame(args.still_frame), shape)).save(args.still)
        print(f"wrote {args.still}", file=sys.stderr)
    if args.gif or args.mp4 or args.frames_dir:
        frames = [to_output(banner.render_frame(i), shape) for i in range(banner.frame_count)]
        print(f"rendered {len(frames)} frames in {time.perf_counter() - started:.1f} s", file=sys.stderr)
        if args.mp4:
            encode_mp4(frames, config["loop"]["fps"], args.mp4, profile.get("mp4_crf", 18))
            print(f"wrote {args.mp4} ({args.mp4.stat().st_size / 1e6:.2f} MB)", file=sys.stderr)
        frames = temporal_deadband(frames, profile["temporal_deadband"])
        if args.frames_dir:
            args.frames_dir.mkdir(parents=True, exist_ok=True)
            for i, f in enumerate(frames):
                Image.fromarray(f).save(args.frames_dir / f"frame_{i:04d}.png")
        if args.gif:
            encode_gif(frames, config["loop"]["fps"], args.gif, colours=profile["colours"],
                       dither=profile["dither"], bayer_scale=profile["bayer_scale"])
            print(f"wrote {args.gif} ({args.gif.stat().st_size / 1e6:.2f} MB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
