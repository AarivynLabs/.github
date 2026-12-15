#!/usr/bin/env python3
"""Validate the Aarivyn organisation profile repository.

Checks the files, documentation links, banner configuration, generated assets
and workflows. Each check reports PASS, WARN or FAIL; the exit code is 1 if
anything failed.

    python scripts/validate_profile.py                  # everything except re-rendering
    python scripts/validate_profile.py --render-check   # also re-render and compare
    python scripts/validate_profile.py --assets-dir out --assets-only   # freshly rendered assets
"""

from __future__ import annotations

import argparse
import json
import py_compile
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageSequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "branding"))
import render_banner as rb  # noqa: E402  (needs the path set above)

REQUIRED_FILES = [
    "README.md", "CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md", ".gitignore",
    "profile/README.md",
    "profile/assets/aarivyn-banner.gif", "profile/assets/aarivyn-banner-static.png", "profile/assets/aarivyn-logo.png",
    "branding/source/original-banner.jpg", "branding/source/original-logo-square.jpg",
    "branding/render_banner.py", "branding/extract_logo.py", "branding/banner_config.json",
    "branding/requirements.txt", "branding/fonts/Inter-Light.otf", "branding/fonts/LICENSE-Inter.txt",
    "scripts/validate_profile.py", "tests/test_render_banner.py",
    "docs/BRAND_GUIDELINES.md", "docs/MAINTAINERS.md", "docs/PUBLISHING.md", "docs/CODESPACES_SETUP.md",
    ".github/workflows/validate-profile.yml", ".github/workflows/render-banner.yml",
]
PROFILE_SECTIONS = [
    "About Aarivyn", "From inquiry to implementation", "Research and development",
    "Engineering and technology development", "Product and venture development",
    "Initial areas of interest", "Research and engineering principles", "Collaboration",
    "Open development and repository licensing",
]
REQUIRED_WORDING = ["Research. Engineering. Ventures.", "From Inquiry to Implementation.",
                    "Inquiry → Research → Experimentation → Engineering → Validation → Application"]
# Decorations the profile deliberately avoids (counters, stats cards, snakes, typing banners, badges).
FORBIDDEN_PATTERNS = [r"komarev\.com", r"visitor", r"github-readme-stats", r"readme-typing-svg", r"trophy",
                      r"snake", r"shields\.io", r"hits\.seeyoufarm", r"profile-counter"]
# The brief targets 5 MB for page weight; above 10 MB is treated as a runaway render.
GIF_TARGET_MB, GIF_LIMIT_MB = 5.0, 10.0


@dataclass
class Report:
    results: list = field(default_factory=list)

    def add(self, status: str, check: str, detail: str = "") -> None:
        self.results.append({"status": status, "check": check, "detail": detail})
        print(f"{status:4}  {check}" + (f": {detail}" if detail else ""))

    def check(self, ok: bool, check: str, detail: str = "") -> bool:
        self.add("PASS" if ok else "FAIL", check, detail)
        return ok

    @property
    def failed(self) -> bool:
        return any(r["status"] == "FAIL" for r in self.results)


# -- files and documents -----------------------------------------------------

def check_required_files(rep: Report) -> None:
    missing = [p for p in REQUIRED_FILES if not (ROOT / p).is_file()]
    rep.check(not missing, "required files present", ", ".join(missing) or f"{len(REQUIRED_FILES)} files")


def github_slug(heading: str) -> str:
    """GitHub's heading anchor: lower-case, drop punctuation, spaces to hyphens."""
    slug = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return slug.replace(" ", "-")


def markdown_targets(text: str):
    text = re.sub(r"```.*?```", "", text, flags=re.S)  # ignore fenced code
    for m in re.finditer(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", text):
        yield m.group(1)
    for m in re.finditer(r"<(?:img|a|source)\b[^>]*?\b(?:src|href|srcset)=\"([^\"]+)\"", text):
        yield m.group(1)


def check_markdown_links(rep: Report) -> None:
    broken, checked = [], 0
    for md in sorted(p for p in ROOT.rglob("*.md") if ".venv" not in p.parts):
        text = md.read_text(encoding="utf-8")
        for target in markdown_targets(text):
            if re.match(r"^[a-z]+:", target):  # external (https:, mailto:)
                continue
            path_part, _, anchor = target.partition("#")
            dest = (md.parent / path_part).resolve() if path_part else md
            checked += 1
            if not dest.exists():
                broken.append(f"{md.relative_to(ROOT)} -> {target}")
                continue
            if anchor and dest.suffix == ".md":
                headings = re.findall(r"^#{1,6}\s+(.+)$", dest.read_text(encoding="utf-8"), flags=re.M)
                if anchor not in {github_slug(h) for h in headings}:
                    broken.append(f"{md.relative_to(ROOT)} -> {target} (no such heading)")
    rep.check(not broken, "internal Markdown links and images resolve", "; ".join(broken) or f"{checked} checked")


def check_profile_readme(rep: Report) -> None:
    text = (ROOT / "profile/README.md").read_text(encoding="utf-8")
    first = next(line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("<p"))
    rep.check("assets/aarivyn-banner.gif" in first, "profile README opens with the animated banner")
    imgs = re.findall(r"<img\b[^>]*>", text)
    rep.check(all(re.search(r'\balt="[^"]{20,}"', i) for i in imgs), "profile images have descriptive alt text",
              f"{len(imgs)} image(s)")
    rep.check(re.search(r"^# Aarivyn\s*$", text, flags=re.M) is not None, "profile README has the '# Aarivyn' title")
    headings = re.findall(r"^## (.+)$", text, flags=re.M)
    missing = [s for s in PROFILE_SECTIONS if s not in headings]
    rep.check(not missing, "profile README sections", ", ".join(missing) or f"{len(headings)} sections")
    missing = [w for w in REQUIRED_WORDING if w not in text]
    rep.check(not missing, "approved wording present", ", ".join(missing) or "descriptor, punchline, progression")
    found = [p for p in FORBIDDEN_PATTERNS if re.search(p, text, flags=re.I)]
    rep.check(not found, "no profile decorations (counters, stats cards, snakes, badges)", ", ".join(found))
    emoji = re.findall(r"[\U0001F300-\U0001FAFF☀-➿]", text)
    rep.check(len(emoji) == 0, "no emoji in profile README", f"{len(emoji)} found")


# -- configuration and code --------------------------------------------------

def check_config(rep: Report, path: Path) -> dict | None:
    try:
        cfg = rb.load_config(path)
    except (OSError, json.JSONDecodeError) as exc:
        rep.check(False, "banner_config.json parses", str(exc))
        return None
    problems = []
    w, h = cfg["source"]["canvas"]
    for name in ("emblem_box", "wordmark_box", "rule_box"):
        x0, y0, x1, y1 = cfg["brand"][name]
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
            problems.append(f"{name} outside canvas")
    for name, value in cfg["palette"].items():
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            problems.append(f"palette.{name} is not #RRGGBB")
    loop = cfg["loop"]
    if not 8 <= loop["duration_s"] <= 12:
        problems.append("loop.duration_s outside 8-12 s")
    delay_cs = 100 / loop["fps"]
    if abs(delay_cs - round(delay_cs)) > 1e-9:
        problems.append(f"fps {loop['fps']} gives a non-integer GIF delay ({delay_cs:.2f} cs), so timing would drift")
    if abs(loop["duration_s"] * loop["fps"] - round(loop["duration_s"] * loop["fps"])) > 1e-9:
        problems.append("duration_s x fps is not a whole number of frames")
    text = cfg["text"]
    if text["descriptor"]["text"] != "RESEARCH · ENGINEERING · VENTURES":
        problems.append("descriptor wording changed")
    if text["punchline"]["text"] != "From Inquiry to Implementation.":
        problems.append("punchline wording changed")
    for name in ("github", "preview", "master"):
        if name not in cfg["output"]:
            problems.append(f"output profile {name!r} missing")
    rep.check(not problems, "banner configuration valid", "; ".join(problems))
    return cfg


def check_python_syntax(rep: Report) -> None:
    files = sorted((ROOT / "branding").glob("*.py")) + sorted((ROOT / "scripts").glob("*.py")) + sorted((ROOT / "tests").glob("*.py"))
    errors = []
    for f in files:
        try:
            py_compile.compile(str(f), doraise=True, cfile=None)
        except py_compile.PyCompileError as exc:
            errors.append(str(exc))
    rep.check(not errors, "Python sources compile", "; ".join(errors) or f"{len(files)} files")


def check_requirements_pinned(rep: Report) -> None:
    lines = [l.strip() for l in (ROOT / "branding/requirements.txt").read_text().splitlines()
             if l.strip() and not l.startswith("#")]
    loose = [l for l in lines if "==" not in l]
    rep.check(not loose, "dependencies pinned to exact versions", ", ".join(loose) or ", ".join(lines))


def check_workflows(rep: Report) -> None:
    for wf in sorted((ROOT / ".github/workflows").glob("*.yml")):
        name = wf.relative_to(ROOT)
        try:
            doc = yaml.safe_load(wf.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            rep.check(False, f"{name} parses as YAML", str(exc))
            continue
        triggers = doc.get("on", doc.get(True))  # PyYAML reads a bare `on` key as True
        problems = []
        if not isinstance(triggers, dict):
            problems.append("no trigger map")
        elif "schedule" in triggers:
            problems.append("scheduled trigger present")
        perms = doc.get("permissions")
        if not isinstance(perms, dict) or any(v != "read" for v in perms.values()):
            problems.append(f"top-level permissions must be read-only, got {perms!r}")
        for job_name, job in doc.get("jobs", {}).items():
            if "permissions" in job and any(v != "read" for v in job["permissions"].values()):
                problems.append(f"job {job_name} requests write permissions")
            for step in job.get("steps", []):
                uses = step.get("uses")
                if uses and not re.fullmatch(r"[\w.-]+/[\w.-]+(/[\w./-]+)?@[0-9a-f]{40}", uses):
                    problems.append(f"action not pinned to a commit SHA: {uses}")
                run = step.get("run", "")
                if re.search(r"\bgit\s+(push|commit)\b", run):
                    problems.append(f"step '{step.get('name')}' commits or pushes")
                if "${{ github.event.inputs" in run or "${{ inputs." in run:
                    problems.append(f"step '{step.get('name')}' interpolates inputs directly into a script")
        rep.check(not problems, f"{name} is valid and least-privilege", "; ".join(problems))


# -- assets ------------------------------------------------------------------

def decode_gif(path: Path):
    im = Image.open(path)
    frames, delays = [], []
    for f in ImageSequence.Iterator(im):
        frames.append(np.asarray(f.convert("RGB")))
        delays.append(f.info.get("duration"))
    return im, np.stack(frames), delays


def check_assets(rep: Report, cfg: dict, assets: Path, render_check: bool) -> None:
    gif_path = assets / "aarivyn-banner.gif"
    profile = cfg["output"]["github"]
    h, w = rb.output_shape(cfg, profile)
    try:
        im, frames, delays = decode_gif(gif_path)
    except (OSError, ValueError) as exc:
        rep.check(False, "banner GIF decodes", str(exc))
        return
    n = len(frames)
    expected_frames = round(cfg["loop"]["duration_s"] * cfg["loop"]["fps"])
    rep.check(im.format == "GIF" and n > 1, "banner is an animated GIF", f"{n} frames")
    rep.check(frames.shape[1:3] == (h, w), "banner dimensions", f"{frames.shape[2]}x{frames.shape[1]}, expected {w}x{h}")
    duration = sum(delays) / 1000
    rep.check(n == expected_frames and abs(duration - cfg["loop"]["duration_s"]) < 0.02 and len(set(delays)) == 1,
              "banner timing", f"{n} frames, {duration:.2f} s, delays {sorted(set(delays))} ms")
    rep.check(im.info.get("loop") == 0, "banner loops indefinitely")
    size_mb = gif_path.stat().st_size / 1e6
    status = "PASS" if size_mb <= GIF_TARGET_MB else ("WARN" if size_mb <= GIF_LIMIT_MB else "FAIL")
    rep.add(status, "banner file size", f"{size_mb:.2f} MB (target {GIF_TARGET_MB} MB, limit {GIF_LIMIT_MB} MB)")

    # The lettering and the halo around it, where moving light is fully suppressed,
    # must not change at all.
    scene = rb.Scene(cfg)
    lockup = rb.resize(scene.lockup_alpha[..., 0], (h, w), Image.BILINEAR) > 0.98
    protected = lockup | (rb.resize(scene.clearance, (h, w), Image.BILINEAR) > 0.999)
    change = int(np.abs(frames[:, protected].astype(np.int16) - frames[0, protected]).max())
    rep.check(change == 0, "branding and its protected halo identical in every frame",
              f"{int(lockup.sum())} lettering and {int((protected & ~lockup).sum())} halo pixels, max change {change}")

    lum = frames.astype(np.float32).mean(axis=3)
    steps = np.abs(np.diff(np.concatenate([lum, lum[:1]]), axis=0)).mean(axis=(1, 2))
    seam, typical = steps[-1], np.median(steps[:-1])
    rep.check(seam <= 1.5 * typical + 0.05, "loop seam no larger than an ordinary frame step",
              f"seam {seam:.3f}, median step {typical:.3f}")
    mean_lum = lum.mean(axis=(1, 2))
    jumps = (np.abs(np.diff(np.concatenate([lum, lum[:1]]), axis=0)) > 64).mean(axis=(1, 2))
    rep.check(np.ptp(mean_lum) < 2.0 and jumps.max() < 0.01, "no flashes",
              f"mean luminance range {np.ptp(mean_lum):.2f}/255, max share of pixels jumping >64 levels {jumps.max():.4f}")
    moving = (np.abs(lum - lum[0]).max(axis=0) > 8).mean()
    rep.check(moving > 0.05, "particles visibly move", f"{moving:.1%} of pixels change by more than 8 levels")

    static = assets / "aarivyn-banner-static.png"
    if static.exists():
        st = np.asarray(Image.open(static).convert("RGB"))
        diff = float(np.abs(st.astype(np.int16) - frames[0]).mean()) if st.shape == frames[0].shape else float("inf")
        rep.check(st.shape[:2] == (h, w) and diff < 4, "static banner matches the first frame", f"mean difference {diff:.2f}")
    logo = assets / "aarivyn-logo.png"
    if logo.exists():
        lw, lh = Image.open(logo).size
        rep.check(min(lw, lh) >= 400, "logo asset dimensions", f"{lw}x{lh}")

    if render_check:
        check_render_matches(rep, cfg, frames, (h, w))


def check_render_matches(rep: Report, cfg: dict, frames: np.ndarray, shape) -> None:
    """Re-render sample frames from source and configuration and compare with the GIF.

    Palette quantisation and the temporal deadband change pixels by a few levels,
    so the measure is the share of pixels that differ by more than 24 levels.
    Calibration on the committed banner: about 0.007% for a matching render, and
    about 1.9% when only the seed differs. The threshold sits between the two.
    """
    banner = rb.Banner(cfg)
    a = banner.render_frame(0)
    rep.check(np.array_equal(a, banner.render_frame(0)), "rendering is deterministic", "frame 0 rendered twice")
    worst = 0.0
    for i in (0, len(frames) // 3, 2 * len(frames) // 3):
        fresh = rb.to_output(banner.render_frame(i), shape).astype(np.int16)
        worst = max(worst, float((np.abs(fresh - frames[i]).max(axis=2) > 24).mean()))
    rep.check(worst < 0.002, "committed GIF matches a fresh render of source and config",
              f"at most {worst:.4%} of pixels differ by more than 24 levels (limit 0.2%) over 3 sampled frames")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validate the Aarivyn organisation profile repository.")
    ap.add_argument("--assets-dir", type=Path, default=ROOT / "profile/assets")
    ap.add_argument("--config", type=Path, default=rb.DEFAULT_CONFIG,
                    help="configuration the assets were rendered with (default: branding/banner_config.json)")
    ap.add_argument("--assets-only", action="store_true", help="only check the assets in --assets-dir")
    ap.add_argument("--render-check", action="store_true", help="re-render sample frames and compare")
    ap.add_argument("--json", type=Path, help="also write the results as JSON")
    ap.add_argument("--markdown", type=Path, help="also write the results as a Markdown table")
    args = ap.parse_args(argv)

    rep = Report()
    if not args.assets_only:
        check_required_files(rep)
        check_python_syntax(rep)
        check_requirements_pinned(rep)
        check_markdown_links(rep)
        check_profile_readme(rep)
        check_workflows(rep)
    cfg = check_config(rep, args.config)
    if cfg is not None:
        check_assets(rep, cfg, args.assets_dir, args.render_check)

    counts = {s: sum(r["status"] == s for r in rep.results) for s in ("PASS", "WARN", "FAIL")}
    print(f"\n{counts['PASS']} passed, {counts['WARN']} warnings, {counts['FAIL']} failed")
    if args.json:
        args.json.write_text(json.dumps({"summary": counts, "results": rep.results}, indent=2) + "\n")
    if args.markdown:
        rows = [f"| {r['status']} | {r['check']} | {r['detail'].replace('|', '/')} |" for r in rep.results]
        args.markdown.write_text(
            f"### Profile validation: {counts['PASS']} passed, {counts['WARN']} warnings, {counts['FAIL']} failed\n\n"
            "| Status | Check | Detail |\n| --- | --- | --- |\n" + "\n".join(rows) + "\n")
    return 1 if rep.failed else 0


if __name__ == "__main__":
    sys.exit(main())
