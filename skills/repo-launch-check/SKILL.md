---
name: repo-launch-check
description: Check a git repository is safe and ready to make public, or to share with recruiters, before pushing it. Finds secrets and API keys (AWS, Azure, GitHub, GitLab, Stripe, OpenAI, Anthropic, Google, Twilio, SendGrid, Supabase, Slack, Discord, npm, PyPI and 20+ more formats, private keys, database URLs, Django keys) in current files and in git history, committed .env files, databases, keys and virtualenvs, and what visitors judge a repo by - README (missing, broken formatting, no setup steps, dead links, placeholder text, wrong clone URL), license, .gitignore, requirements, hard-coded local paths. Gives a READY or NOT READY verdict with a fix for every finding, and runs in CI (fail threshold, baseline, pull-request mode, GitHub annotations, SARIF). Use when asked if a repo is safe to make public, to clean up a portfolio repo, to check for leaked secrets, or to add a secret check to CI.
---

# Repo launch check

This skill **reads the repo and reports. It never changes files, commits, or rewrites history.**
Fixes are applied only when the person agrees.

The checker is `scripts/launch_check.py` (Python 3.9+ standard library; uses `git` if installed).
First time on a machine? Run `python scripts/selftest.py`, which should print 44/44 checks passed.

## 1. Run the check

```bash
python scripts/launch_check.py path/to/repo --history --out path/to/launch-check-report
```

- `--history` scans every past commit for secrets and for sensitive files that were deleted later.
  Always use it before a repo goes public: deleting a secret doesn't remove it from history.
- Keep `--out` outside the repo (or delete the report afterwards) so the report isn't committed.
- Only **tracked** files are checked in a git repo, which is what the public will see. Without git,
  every file in the folder is checked.
- History findings say which commit added the secret and, if it was deleted, which commit removed it.
  A secret that's still in the current files is reported once, with how long it has been in history.

It prints a JSON summary with a verdict (`READY` means no critical or high findings) and writes
`report.md` and `findings.json`.

## 2. Explain the result

Start with the verdict in one line, then:
1. **Critical:** live-looking credentials and committed `.env`/key files. Say plainly: *the credential
   must be revoked and replaced at the provider*, because removing it from the code doesn't help anyone who
   already has a copy. Name the provider's page for it if you know it (e.g. GitHub > Settings > Developer
   settings > Personal access tokens).
2. **High:** databases, credentials in history, a broken README or no README at all.
3. **Medium and low:** license, `.gitignore`, local paths, large files, README polish. Group them.

Rules:
- **Never print a secret value.** The report masks them; refer to file and line.
- **Check before calling something a leak.** Pattern matches can be test fixtures or documentation
  examples. Open the line. If it's clearly fake, say so and suggest adding `# launch-check: ignore`
  to that line, or a `.launchcheckignore` entry for a whole folder (`references/fixes.md`).
- **Severity reflects what the key can do.** Supabase anon keys aren't reported (public by design);
  a Supabase `service_role` key is critical. Google API keys are high, not critical, because web keys
  are visible by design, but they must be restricted. Stripe test keys and passwords in tests or docs are low.
- **Django `django-insecure-` keys** are reported as medium: they're the default development key.
  Fine if never used in production; a deployment needs a new key from the environment.
- **History findings:** explain the options honestly. Revoking the credential is the real fix. Rewriting
  history (`git filter-repo`) is optional once it's dead, and it breaks everyone else's clones and open PRs.
  For a solo portfolio repo it's reasonable; for a shared repo, ask first.

`references/fixes.md` has copy-paste fixes for each finding, and where to revoke each provider's keys.

## In CI

If the person wants the check on every push or pull request, copy `assets/launch-check.yml` to
`.github/workflows/launch-check.yml` in their repo and explain its two modes: pull requests check only
what changed (`--diff-base`), pushes to main check everything with history. For a repo that already has
accepted findings, suggest `--baseline` so only new ones fail the build. The options are in
`references/fixes.md` under "Run it in CI".

## 3. Fix, with permission

Offer to fix what can be fixed in the repo, one group at a time:
- Untrack files without deleting them: `git rm --cached <file>` (`-r` for folders), then add to `.gitignore`.
- Move secrets to environment variables and show how to set them locally.
- Write or repair the README (title, what it does, screenshot, setup commands from clone to running, license).
- Add a LICENSE (MIT unless the person says otherwise) and a `.gitignore` for their stack.

Then run the check again and show the before and after verdicts. The person commits and pushes.

## Don'ts

- Don't push, force-push, rewrite history or delete files.
- Don't say a repo is "secure". Say it passed these checks.
- Don't paste the contents of `.env` or key files into the reply, even partially.
