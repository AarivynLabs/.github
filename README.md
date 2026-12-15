# Aarivyn `.github` repository

This repository holds Aarivyn's public GitHub organisation profile, the sources and tooling that produce its animated banner, and the organisation-wide default community files.

- **The public profile** is [`profile/README.md`](profile/README.md). GitHub shows it on the organisation's overview page.
- **The default community files**, [`CONTRIBUTING.md`](CONTRIBUTING.md), [`SECURITY.md`](SECURITY.md) and [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md), apply to every Aarivyn repository that does not provide its own.

This file explains how to maintain the repository itself.

## Layout

```text
.
├── profile/
│   ├── README.md                    public organisation profile
│   └── assets/
│       ├── aarivyn-banner.gif       animated banner, 1200x450, 10 s loop (generated)
│       ├── aarivyn-banner-static.png first frame of the banner (generated)
│       └── aarivyn-logo.png         emblem and wordmark on obsidian (generated)
├── branding/
│   ├── source/                      supplied artwork, preserved unmodified
│   ├── fonts/                       Inter Light and its licence (SIL OFL 1.1)
│   ├── render_banner.py             banner renderer
│   ├── extract_logo.py              logo extraction
│   ├── banner_config.json           every rendering control
│   └── requirements.txt             pinned Python dependencies
├── scripts/validate_profile.py      repository and asset validation
├── tests/test_render_banner.py      renderer unit tests
├── docs/
│   ├── BRAND_GUIDELINES.md          identity, palette, typography, usage rules
│   ├── MAINTAINERS.md               regenerating, validating and changing the assets
│   ├── PUBLISHING.md                integrating changes into the live repository
│   └── CODESPACES_SETUP.md          the same, step by step in GitHub Codespaces
└── .github/workflows/
    ├── validate-profile.yml         tests and validation on pull requests
    └── render-banner.yml            manual re-render, uploaded for review
```

## Quick start

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r branding/requirements.txt
python -m unittest discover -s tests -v
python scripts/validate_profile.py --render-check
```

Regenerating the assets also needs FFmpeg:

```bash
python branding/render_banner.py --profile github \
    --gif profile/assets/aarivyn-banner.gif --still profile/assets/aarivyn-banner-static.png
python branding/extract_logo.py profile/assets/aarivyn-logo.png
```

See [docs/MAINTAINERS.md](docs/MAINTAINERS.md) for the configuration reference, the encoding trade-offs and how to replace the logo with a vector master.

## Rules for changes

- **Branding.** The emblem, wordmark, wording and palette change only with approval. See [docs/BRAND_GUIDELINES.md](docs/BRAND_GUIDELINES.md).
- **Generated assets.** Files in `profile/assets/` are generated. Change the source or the configuration, re-render, and commit both together. The validator detects assets that no longer match their sources.
- **Workflows.** Workflows never commit, push or publish. Rendered output is uploaded for human review, and adopted through a normal pull request.
- **Merging.** Everything reaches the default branch through a reviewed pull request. See [docs/PUBLISHING.md](docs/PUBLISHING.md).
