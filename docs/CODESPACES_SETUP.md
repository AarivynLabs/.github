# Integrating the package with GitHub Codespaces

These steps integrate `aarivyn-github-profile-final.zip` into Aarivyn's existing public `.github` repository entirely in the browser, using GitHub Codespaces. You then validate the result, commit it under your own identity and open a pull request. Nothing becomes public until an authorised administrator merges that pull request.

Replace `<ORGANISATION>` with the organisation's GitHub name throughout.

## 0. Before you start

- You need write access to `<ORGANISATION>/.github`, and Codespaces must be allowed for you. Codespaces usage is billed or counted against a quota according to your account and organisation settings; delete the codespace when you finish (step 11).
- Read [PUBLISHING.md](PUBLISHING.md), especially **Information Aarivyn must supply before publication**.
- **`.github` is a public repository.** Once you push in step 9, the branch, the pull request, its diff and its workflow logs are visible to anyone, even though the organisation profile changes only on merge. If the pending placeholders in `SECURITY.md` and `CODE_OF_CONDUCT.md` must not be seen publicly, fill them in before step 9.

## 1. Open the repository in a codespace

1. Go to `https://github.com/<ORGANISATION>/.github`.
2. Select **Code → Codespaces → Create codespace on main** (or your default branch).
3. Wait for the editor to open. It opens a terminal at `/workspaces/.github`; if it doesn't, use **Terminal → New Terminal**.

## 2. Upload the ZIP

First make sure the archive tools are present. Most codespace images include them; this installs them if not:

```bash
command -v unzip >/dev/null && command -v rsync >/dev/null \
  || { sudo apt-get update && sudo apt-get install -y unzip rsync; }
unzip -v | head -n 1 && rsync --version | head -n 1    # both must print a version
```

Drag `aarivyn-github-profile-final.zip` from your computer into the **Explorer** panel on the left, onto the top-level folder. Then move it out of the repository, so it can never be committed, and unpack it:

```bash
mv /workspaces/.github/aarivyn-github-profile-final.zip /tmp/
mkdir -p /tmp/aarivyn-import
unzip -q /tmp/aarivyn-github-profile-final.zip -d /tmp/aarivyn-import
ls -A /tmp/aarivyn-import/aarivyn-github-profile
```

The listing should include `.github`, `.gitignore`, `branding`, `docs`, `profile`, `scripts`, `tests` and the four root Markdown files.

If the folder name is different, adjust the paths below. The ZIP contains a single top-level folder, `aarivyn-github-profile`.

## 3. Create a branch

```bash
cd /workspaces/.github
git status --short          # should print nothing: start from a clean checkout
git switch -c branding/aarivyn-profile
git branch --show-current   # branding/aarivyn-profile
```

## 4. See what will change, then copy

First, record what the copy would do without changing anything. The copy adds and updates files and never deletes any:

```bash
rsync -a --dry-run --itemize-changes /tmp/aarivyn-import/aarivyn-github-profile/ ./ > /tmp/rsync-plan.txt
wc -l /tmp/rsync-plan.txt                 # must be more than 0; if rsync printed an error, stop and fix it
grep '^>f[^+]' /tmp/rsync-plan.txt        # existing files that would be overwritten
```

In the plan, `>f+++++++++` marks a new file, and any other `>f` line marks an existing file that would be overwritten. If the last command prints nothing, no existing file will change.

Files in the repository that are not in the package are never touched. For each existing file that would be replaced (for example `README.md`, `profile/README.md` or `.gitignore`), compare it with the incoming version and decide whether anything in it must be kept:

```bash
git diff --no-index README.md /tmp/aarivyn-import/aarivyn-github-profile/README.md
```

Then copy:

```bash
rsync -a /tmp/aarivyn-import/aarivyn-github-profile/ ./
git status
```

If you decide to keep an existing file as it was, restore it with `git restore <file>`, and merge in any wanted content by hand. Note that the validator expects the files listed in `scripts/validate_profile.py` (for example `CODE_OF_CONDUCT.md`) to be present.

## 5. Check your Git identity

Codespaces normally configures Git with your GitHub name and email. Confirm that it is you:

```bash
git config user.name
git config user.email
```

If either is wrong, set it for this repository only, using your own details:

```bash
git config user.name "Your Name"
git config user.email "you@example.com"
```

## 6. Install the tools

```bash
python3 --version                      # needs 3.12 or newer
python3 -m venv .venv
. .venv/bin/activate
pip install -r branding/requirements.txt
```

`.venv/` is listed in `.gitignore` and will not be committed. FFmpeg is only needed if you want to re-render the banner (step 8):

```bash
sudo apt-get update && sudo apt-get install -y ffmpeg
```

## 7. Validate

```bash
python -m unittest discover -s tests -v
python scripts/validate_profile.py --render-check
```

Both commands must end without failures. The validator's last line should read `… passed, 0 warnings, 0 failed`.

## 8. Optional: confirm the banner reproduces

```bash
python branding/render_banner.py --profile github --gif /tmp/rerender.gif
cmp /tmp/rerender.gif profile/assets/aarivyn-banner.gif && echo "identical" || echo "bytes differ"
```

"Bytes differ" can be expected if the codespace has a different FFmpeg version from the one used to produce the package. To check the image rather than the bytes:

```bash
mkdir -p /tmp/rerender && cp /tmp/rerender.gif /tmp/rerender/aarivyn-banner.gif
python scripts/validate_profile.py --assets-only --assets-dir /tmp/rerender
```

## 9. Commit and push

Remember: this push makes the branch publicly visible (see step 0).

```bash
git status                      # only the intended files; no .venv, no ZIP
git add -A
git diff --cached --stat        # final review of what will be committed
git commit -m "Add organisation profile, branding sources and validation"
git push -u origin branding/aarivyn-profile
```

## 10. Open the pull request

With the GitHub CLI, which is available in codespaces:

```bash
gh pr create --base main --head branding/aarivyn-profile \
  --title "Add Aarivyn organisation profile and branding" \
  --body "Adds the public organisation profile (profile/README.md), animated banner and branding sources, organisation-wide contribution and security guidance, validation tooling and two workflows. See docs/PUBLISHING.md for the pre-merge checklist."
```

Alternatively, open `https://github.com/<ORGANISATION>/.github`, select **Compare & pull request**, and fill in the same details.

Then:

1. Open the pull request's **Checks** tab. **Validate profile** should run and pass. Its summary lists every check.
2. Open **Files changed → `profile/README.md` → View file** to see the README rendered on the branch.
3. Work through the **Before merging** checklist in [PUBLISHING.md](PUBLISHING.md). Push any further commits to the same branch.
4. An authorised administrator reviews and merges, only once the pending information in PUBLISHING.md has been supplied.

The **Render banner** workflow appears under **Actions** only after the merge, because GitHub lists manually triggered workflows from the default branch.

## 11. Clean up

When the pull request is open and pushed, delete the codespace: on `https://github.com/codespaces`, use **⋯ → Delete**. Unpushed work in it is lost, so push first.

After the merge, follow **After merging** in [PUBLISHING.md](PUBLISHING.md) to check the live organisation page.
