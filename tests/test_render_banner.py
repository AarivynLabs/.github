"""Unit tests for the banner renderer.

Run from the repository root:  python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "branding"))
import render_banner as rb  # noqa: E402


class ImageUtilities(unittest.TestCase):
    def test_gaussian_blur_preserves_mass_and_matches_variance(self):
        for sigma in (0.7, 3.0):
            img = np.zeros((81, 81), np.float32)
            img[40, 40] = 1.0
            out = rb.gaussian_blur(img, sigma)
            self.assertAlmostEqual(float(out.sum()), 1.0, places=4)
            xs = np.arange(81) - 40
            variance = float((out.sum(axis=0) * xs ** 2).sum())
            self.assertAlmostEqual(variance, sigma ** 2, delta=0.15 * sigma ** 2 + 0.05)

    def test_splat_conserves_energy_and_centroid(self):
        rgb = np.array([[10.0, 10.0, 10.0], [4.0, 4.0, 4.0]], np.float32)
        out = rb.splat((20, 20), np.array([5.25, 12.5]), np.array([7.75, 3.0]), rgb)
        self.assertAlmostEqual(float(out[..., 0].sum()), 14.0, places=4)
        ys, xs = np.mgrid[0:20, 0:20]
        first = out[..., 0] * (ys > 5)
        self.assertAlmostEqual(float((first * xs).sum() / first.sum()), 5.25, places=4)
        self.assertAlmostEqual(float((first * ys).sum() / first.sum()), 7.75, places=4)

    def test_convex_hull_drops_interior_points(self):
        pts = np.array([[0, 0], [4, 0], [4, 4], [0, 4], [2, 2], [1, 3]], float)
        hull = rb.convex_hull(pts)
        self.assertEqual({tuple(p) for p in hull}, {(0, 0), (4, 0), (4, 4), (0, 4)})

    def test_dilate_grows_by_radius(self):
        mask = np.zeros((21, 21), bool)
        mask[10, 10] = True
        grown = rb.dilate(mask, 3)
        self.assertEqual(int(grown.sum()), 49)
        self.assertTrue(grown[7, 13] and not grown[6, 10])

    def test_temporal_deadband_error_is_bounded(self):
        rng = np.random.default_rng(0)
        frames = [rng.integers(0, 256, (8, 8, 3), dtype=np.uint8) for _ in range(6)]
        held = rb.temporal_deadband(frames, 4)
        for original, out in zip(frames, held):
            self.assertLessEqual(int(np.abs(original.astype(int) - out.astype(int)).max()), 4)

    def test_apply_override_sets_nested_values_and_rejects_unknown_keys(self):
        cfg = {"continuum": {"lines": 24}, "orbits": [{"brightness": 1}]}
        rb.apply_override(cfg, "continuum.lines=18")
        rb.apply_override(cfg, "orbits.0.brightness=2.5")
        self.assertEqual(cfg["continuum"]["lines"], 18)
        self.assertEqual(cfg["orbits"][0]["brightness"], 2.5)
        with self.assertRaises(SystemExit):
            rb.apply_override(cfg, "continuum.unknown=1")


class BannerBehaviour(unittest.TestCase):
    """Properties the brief depends on, tested on the real configuration."""

    @classmethod
    def setUpClass(cls):
        cls.config = rb.load_config()
        cls.banner = rb.Banner(cls.config)

    def layers(self):
        b = self.banner
        return [b.field, b.anchored, b.continuum, *b.sphere_layers]

    def test_every_motion_layer_is_periodic(self):
        for layer in self.layers():
            with self.subTest(layer=type(layer).__name__):
                start, end = layer.render(0.0), layer.render(1.0)
                self.assertLess(float(np.abs(start - end).max()), 1e-2)

    def test_field_crossfade_conserves_brightness(self):
        field = self.banner.field
        totals = [float(field.render(p).sum()) for p in (0.0, 0.25, 0.5, 0.75)]
        static = float((field.energy * field.tint.mean(axis=1)).sum()) * 3
        for t in totals:
            # Twinkle is zero-mean per particle; only its sum over particles varies.
            self.assertAlmostEqual(t / static, 1.0, delta=0.03)

    def test_lockup_identical_across_frames(self):
        alpha = self.banner.scene.lockup_alpha[..., 0] > 0.999
        first = self.banner.render_frame(0)[alpha]
        for i in (17, 63, 101):
            self.assertTrue(np.array_equal(first, self.banner.render_frame(i)[alpha]), f"frame {i}")

    def test_brand_pixels_come_from_the_artwork(self):
        scene = self.banner.scene
        inside = scene.brand_alpha > 0.999
        self.assertGreater(int(inside.sum()), 5000)
        self.assertTrue(np.allclose(scene.lockup_rgb[inside], scene.source[inside], atol=1e-3))

    def test_rendering_is_deterministic(self):
        again = rb.Banner(self.config)
        self.assertTrue(np.array_equal(self.banner.render_frame(40), again.render_frame(40)))

    def test_retired_text_is_gone(self):
        scene = self.banner.scene
        x0, y0, x1, y1 = self.config["brand"]["retired_text_boxes"][1]
        region = scene.lockup_rgb[y0:y1, x0:x1]
        old_blue = (region[..., 2] - region[..., 0] > 40) & (region[..., 2] > 120)
        # Only the new accent word may be blue, and it sits right of the rule's centre.
        cols = np.nonzero(old_blue.any(axis=0))[0] + x0
        self.assertTrue(cols.size == 0 or cols.min() > 800)

    def test_descriptor_spans_rule(self):
        scene = self.banner.scene
        rows = slice(280, 318)
        cols = np.nonzero((scene.text_alpha[rows] > 0.5).any(axis=0))[0]
        inset = self.config["text"]["rule_inset_px"]
        x0, _, x1, _ = self.config["brand"]["rule_box"]
        self.assertLessEqual(abs(cols.min() - (x0 + inset)), 3)
        self.assertLessEqual(abs(cols.max() - (x1 - inset)), 3)


if __name__ == "__main__":
    unittest.main()
