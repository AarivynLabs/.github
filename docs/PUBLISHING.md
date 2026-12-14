# Publishing the profile

This explains how an authorised Aarivyn administrator integrates this work into the organisation's existing `.github` repository. For a step-by-step version in GitHub Codespaces, without a local terminal, see [CODESPACES_SETUP.md](CODESPACES_SETUP.md).

## Principles

- **Integrate into the existing repository** through a branch and a pull request. Do not delete and recreate the repository, force-push, or rewrite its history.
- **Review the diff.** Where this work replaces an existing file (for example `profile/README.md`), the pull request should show it.
- **Commit as yourself.** Use your own name and an email associated with your GitHub account.
- **The profile changes only on merge, but the branch is public as soon as it is pushed.** The organisation profile shows `profile/README.md` from the default branch only. However, `.github` is a public repository, so any branch pushed to it, the pull request, its diff and its workflow logs are visible to anyone from the moment of the push. Forks of a public repository are public as well.

## Information Aarivyn must supply before publication

None of this has been invented. The package contains clearly marked placeholders, which remain pending until Aarivyn approves them.

| # | Item | Where it goes | Current state |
| --- | --- | --- | --- |
| 1 | Security reporting contact (email address or form) | `SECURITY.md`, the `[SECURITY CONTACT …]` placeholder | Pending |
| 2 | Decision on private vulnerability reporting for public repositories | Repository settings; `SECURITY.md` already prefers it where enabled | Pending |
| 3 | Code-of-conduct reporting contact | `CODE_OF_CONDUCT.md`, the `[CONDUCT REPORTING CONTACT …]` placeholder | Pending |
| 4 | Code-of-conduct handling process (who reviews reports, and the possible responses) | `CODE_OF_CONDUCT.md`, the *Reporting* and *Responses* sections; then remove the draft notice | Pending |
| 5 | Formal approval of the code of conduct | Remove the "draft for organisational approval" notice once adopted | Pending |
| 6 | Public contact email or website for the organisation | Organisation **Settings → Profile**; the README points readers there | Pending |
| 7 | Confirmation that `CONTRIBUTING.md`, `SECURITY.md` and `CODE_OF_CONDUCT.md` should become defaults for every Aarivyn repository | Decision only | Pending |
| 8 | The organisation's GitHub name and default branch | Commands in these documents; `branches:` in `validate-profile.yml` if the default branch is not `main` | Pending |
| 9 | Optional: original vector or high-resolution logo artwork | `branding/source/`, see MAINTAINERS.md | Optional |

Response-time commitments, a bug bounty or a disclosure programme should be added only if Aarivyn decides to offer them. The documents deliberately make none.

## Before merging

Because the branch is public as soon as it is pushed (see above), decide first whether the placeholders may be visible while they are still pending. If not, complete items 1–5 in the codespace or local clone **before** the first push.

- [ ] **Security contact.** Items 1–2 are supplied, and the placeholder in `SECURITY.md` is replaced.
- [ ] **Code of conduct.** Items 3–5 are supplied and the draft notice is removed. The file must stay in the pull request: the profile README links to it, and the validator requires it.
- [ ] **Contact details.** Item 6 is set in the organisation settings.
- [ ] **Organisation-wide defaults.** Item 7 is confirmed.
- [ ] **Default branch.** The validation workflow runs on pushes to `main`. If the default branch has another name, update `branches:` in `.github/workflows/validate-profile.yml`.
- [ ] **Checks.** The **Validate profile** check passes on the pull request, and a maintainer has looked at the rendered README on the branch.

## Procedure with a local clone

```bash
git clone https://github.com/<ORGANISATION>/.github.git aarivyn-dot-github
cd aarivyn-dot-github
git switch -c branding/aarivyn-profile

# Copy the contents of the package into the repository root (adds and updates files, deletes nothing).
rsync -a --dry-run --itemize-changes /path/to/aarivyn-github-profile/ ./ > /tmp/rsync-plan.txt
grep '^>f[^+]' /tmp/rsync-plan.txt        # existing files that would be overwritten (no output: none)
rsync -a --itemize-changes /path/to/aarivyn-github-profile/ ./

git status                  # review every change
python3 -m venv .venv && . .venv/bin/activate
pip install -r branding/requirements.txt
python -m unittest discover -s tests -v
python scripts/validate_profile.py --render-check

git add -A
git commit -m "Add organisation profile, branding sources and validation"
git push -u origin branding/aarivyn-profile
```

Then open a pull request into the default branch, wait for **Validate profile** to pass, and request review.

To preview before merging, open `profile/README.md` on the branch in GitHub's file view. Relative image paths resolve there, as they will on the profile.

## After merging

1. Open `https://github.com/<ORGANISATION>` and check that the banner animates, the text below it reads correctly, and the page works in light and dark themes and on a phone.
2. Follow the links at the end of the profile README. If the relative links to `CONTRIBUTING.md`, `SECURITY.md` or `CODE_OF_CONDUCT.md` do not resolve on the organisation overview page, replace them with absolute URLs of the form `https://github.com/<ORGANISATION>/.github/blob/main/CONTRIBUTING.md`, and run the validator again.
3. Optionally run **Actions → Render banner → Run workflow** to confirm that hosted rendering works. It uploads an artifact and changes nothing.

## Rolling back

Revert the merge commit through a new pull request (**Revert** on the merged pull request, or `git revert -m 1 <merge-commit>`). Do not force-push the default branch.
