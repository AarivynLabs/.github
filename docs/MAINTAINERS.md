# Maintaining the profile and banner

This guide explains how to regenerate, validate, preview and change the branding assets. For publishing changes to GitHub, see [PUBLISHING.md](PUBLISHING.md).

## Setup

Requirements: Python 3.12 or newer, and FFmpeg for encoding. FFmpeg is only needed to write GIF or MP4 files; tests and validation run without it.

```bash
python3 -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r branding/requirements.txt
```

The dependencies are NumPy, Pillow and PyYAML, pinned to exact versions.

## Everyday commands

Run these from the repository root.

```bash
# Tests and validation
python -m unittest discover -s tests -v
python scripts/validate_profile.py                  # files, links, README, workflows, config, assets
python scripts/validate_profile.py --render-check   # also re-renders sample frames and compares them with the GIF

# Regenerate the published assets
python branding/render_banner.py --profile github \
    --gif profile/assets/aarivyn-banner.gif --still profile/assets/aarivyn-banner-static.png
python branding/extract_logo.py profile/assets/aarivyn-logo.png

# Previews
python branding/render_banner.py --profile preview --gif /tmp/preview.gif   # 800x300, quicker to review
python branding/render_banner.py --profile master --mp4 /tmp/master.mp4     # 1600x600 H.264
python branding/render_banner.py --still /tmp/frame.png --still-frame 60     # any single frame
```

A full GitHub-size render takes about 25 seconds on two CPU cores. Rendering is deterministic: the same configuration, dependency versions and FFmpeg version produce a byte-identical GIF.

## How the renderer works

`branding/render_banner.py` reads `branding/banner_config.json`, builds the scene from `branding/source/original-banner.jpg`, and renders every frame on a 1600×600 master canvas before resampling it to the output size.

| Layer | What it is | How it moves |
| --- | --- | --- |
| Plate | The artwork with free-floating particles lifted out, the retired tagline removed and the old smudge cleaned | Static |
| Field | About 6,100 particles: the artwork's own, plus about 600 synthesised where the source had a dark card behind the lockup | Drift along the milky band (two cross-fading copies per particle keep brightness constant) |
| Anchored | About 6,200 particles of the hand, sphere and brightest stars, left in the plate | Brightness shimmer only; geometry never moves |
| Continuum | About 560 particles on 24 trajectories traced through a curl-noise flow field | Travel, ease, scatter and undulate along the trajectories; two icy-blue pulses |
| Sphere | Surface points, internal poloidal circulation, two orbits | Slow rotation and circulation |
| Lockup | Emblem and wordmark from the artwork through a shape-following matte, plus the descriptor and punchline in Inter Light | Never: identical in every frame |

Every motion is a periodic function of the loop phase, so the last frame flows into the first. The comments in the source explain the non-obvious parts: the matte construction, the curl-noise field, the seamless-loop techniques and the encoding.

## Configuration reference

All controls are in `branding/banner_config.json`. Any value can also be overridden for a single render: `--set continuum.lines=20` (repeatable), plus `--seed`, `--duration` and `--fps`. Add `--write-config used.json` to record exactly what was rendered.

| Control | Key | Notes |
| --- | --- | --- |
| Random seed | `seed` | Changes every random choice; the composition stays the same |
| Duration, frame rate | `loop.duration_s`, `loop.fps` | Keep 8 to 12 s. GIF delays are whole centiseconds, so use 10, 12.5, 20 or 25 fps |
| Output resolution | `output.<profile>.scale` | 0.75 gives 1200×450 |
| Output quality and size | `output.<profile>.colours`, `.temporal_deadband`, `.dither` | See the encoding study below |
| Particle count | `continuum.lines`, `continuum.particles_per_line`, `brand.card_fill.density_scale`, `particles.detect_threshold` | Detection threshold controls how many source particles are lifted out |
| Particle size | `particles.point_softness_px`, `particles.halo` | Softness is a Gaussian sigma on the master canvas |
| Movement intensity | `field.drift_px`, `continuum.travel_px`, `continuum.wave_px`, `continuum.scatter_px` | Distances per 10 s loop on the master canvas |
| Brightness and twinkle | `continuum.brightness`, `field.twinkle`, `field.structure_twinkle` | |
| Colour | `palette`, `particles.icy_fraction`, `continuum.pulses` | Keep icy blue rare |
| Sphere motion | `sphere_shell`, `internal_circulation`, `orbits` | `turns_per_loop` must stay a whole number for a seamless loop |
| Branding masks | `brand.clearance_px`, `brand.clearance_feather_px` | Size of the halo that keeps moving light off the lettering |
| Brand geometry | `brand.*_box`, `brand.retired_text_boxes`, `brand.cleanup_*` | Measured on the source artwork; change only if the source changes |
| Text | `text` | Wording is checked by the validator and must not change without approval |

## Encoding study

The study was measured at 1200×450 with a 10-second loop, before the final tuning of the Gaussian blur (which made the final file 4% smaller). Sizes are in MB.

| Frame rate | Colours | Deadband 3 | Deadband 4 | Deadband 5 |
| --- | --- | --- | --- | --- |
| 12.5 fps | 128 | 6.68 | 5.78 | 5.09 |
| 12.5 fps | 160 | 6.79 | 5.87 | 5.19 |
| 10 fps | 128 | 5.74 | 4.99 | 4.36 |
| 10 fps | 160 | 5.84 | 5.03 | 4.44 |

- **Dither** (Bayer scale 3, 4 or 5, or none) changed the size by less than 1%.
- **Content** mattered most. Reducing field drift from 22 to 17 px, continuum particles per trajectory from 30 to 24, and twinkle from 0.25/0.20 to 0.20/0.15 each saved about 0.5 MB.
- **Chosen settings:** 12.5 fps, 128 colours, deadband 4, with those content reductions. This keeps the smoother frame rate. The deadband holds pixels that change by 4 levels or less; the measured mean error from it is 0.65 levels out of 255.

## Replacing the logo with a vector master

The emblem and wordmark are currently raster pixels from the supplied banner. To use a better master:

1. Export the lockup (emblem and wordmark, without tagline) from the vector source as a PNG with transparency, at least 2400 px wide.
2. Save it as `branding/source/aarivyn-lockup.png`, and keep the originals.
3. Set `brand.logo_override` to `{"image": "source/aarivyn-lockup.png", "box": [370, 215, 960, 362]}`. The image is fitted into the box with its aspect ratio preserved, and its alpha becomes the brand matte.
4. Render a still and check the alignment with the descriptor and rule. Adjust `box` and `text.*.baseline_y` if needed.
5. Re-render all assets, run the validator, and update `profile/assets/aarivyn-logo.png` from the same master.

## Changing the wording or typography

Wording changes need approval (see [BRAND_GUIDELINES.md](BRAND_GUIDELINES.md)). After an approved change, also update `REQUIRED_WORDING` and the wording checks in `scripts/validate_profile.py`. Size and position are set by `text.*.size_px` and `text.*.baseline_y`. The descriptor's letter-spacing is solved automatically so that it spans the rule.

## Workflows

| Workflow | Trigger | What it does |
| --- | --- | --- |
| `validate-profile.yml` | Pull requests and pushes to `main` that touch relevant paths; manual | Installs pinned dependencies, runs the unit tests, runs the validator with `--render-check`, and writes a summary table |
| `render-banner.yml` | Manual only | Renders the GIF, static frame, logo and (optionally) the MP4 master, validates them, reports whether they match the committed files, and uploads them as a 14-day artifact. **It never commits or publishes.** |

Both workflows use read-only permissions and actions pinned to commit SHAs. To adopt a rendered artifact, download it, review it, then commit it through a normal pull request.

GitHub lists a manual (`workflow_dispatch`) workflow only once its file exists on the default branch, so the render workflow becomes available after the first merge.

## Local checks compared with hosted runs

Running the tests and validator locally checks the same things as the hosted workflow, but with your local software. A hosted run on GitHub is the authoritative record for a pull request. In particular, a GitHub runner may have a different FFmpeg version, which can change the GIF's bytes but not its validated properties.

## Troubleshooting

- **`ffmpeg is required`**: install FFmpeg (`sudo apt-get install ffmpeg`, `brew install ffmpeg`, or the official Windows build) and make sure it is on `PATH`.
- **Middots sit low in the descriptor**: Pillow was built without libraqm. The pinned Pillow wheels include it; avoid source builds.
- **"committed GIF matches a fresh render" fails**: the assets are older than the source or config. Regenerate them.
- **File size warning**: see the encoding study above. Prefer reducing content over lowering the frame rate.
