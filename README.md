# open-pushscan

**English** | [繁體中文](https://github.com/yu-ken0207/open-pushscan/blob/main/README.zh-TW.md)

Before you commit or push, open-pushscan looks for things that should not be public: who you are, your computer's
names, your organisation's internal details, passwords and keys. If it finds any, it stops the commit or push and
tells you how to fix it.

It finds your computer's names and network addresses by itself, so there is nothing to set up.

![A live payment key is about to be committed; open-pushscan stops the commit and says how to fix it; after the fix, the commit and push go through](https://raw.githubusercontent.com/yu-ken0207/open-pushscan/main/docs/demo.gif)

## Get started

```
pip install open-pushscan
open-pushscan setup
```

That's it. Commit and push as usual; open-pushscan only speaks up when it finds something.

`setup`:

- makes every repository on this computer checked, including ones you clone later
- finds the names and network addresses that identify you (called "fingerprints" below) and shows them to you
- asks whether you have team rules to use; press Enter if not
- if you have Claude Code or Codex, stops them from skipping the checks

> Typed `open-pushscan` and got "command not found"? This is common on Windows, where pip installs it in a folder
> outside PATH. Use `python -m open_pushscan` instead, for example `python -m open_pushscan setup`. open-pushscan's
> own messages also show the form that runs on your computer.

## When something is found

```
open-pushscan stopped this push (it goes to a public repo)

1. src/app.py line 12 | Your account folder on this computer
   /home/you/
   Why: The path shows your account name and how your folders are laid out
   Fix: Use a relative path, or ~ for the home folder

2. photo.jpg hidden details | GPS location inside a photo
   25.04, 121.55
   Why: The photo records where it was taken, which may be your home or office
   Fix: Save a copy without location (most photo apps have "remove location")

Fix these, commit again, then push.
If item 1 is fine: open-pushscan allow 1
```

- **Fix what the report says**, then commit again.
- **It's fine?** `open-pushscan allow 1` (use the number from the report). It asks you once more and only works in a
  terminal you opened yourself, so an AI assistant cannot allow things for you. You can also add
  `open-pushscan: allow` to the end of that line; lines with it are listed on every commit, so if someone else added
  one, you will notice.
- **Pushing to a private repository?** It is stopped too. Private repositories often end up public one day; checked
  like public ones from the first commit, they can simply be switched to public, with no history to throw away. For a
  repository that will never be public, run `open-pushscan mark private-only` once; from then on you only get reminders.

## What it checks

| | Examples |
|---|---|
| Your computer | host name, account name, home folder, network and Tailscale addresses, ssh hosts, the email in your git settings — found automatically |
| Team rules | your organisation, project and client names, internal domains (shared through a private repository) |
| Private network | private IP addresses, internal host names, MAC addresses |
| Local paths | `/home/you/…`, `C:\Users\you\…` |
| Personal data | email addresses, Taiwan ID numbers, mobile numbers |
| Passwords and keys | GitHub, AWS, Google, OpenAI, Anthropic, Slack and other keys, private keys, passwords written in code, webhook URLs; also uses [gitleaks](https://github.com/gitleaks/gitleaks) if you have it |
| Sensitive files | `.env`, `id_rsa`, `*.pem`, `credentials.json`, kubeconfig, AI chat logs, files over 50 MB |
| Commit details | author name and email, commit messages, tag names |
| Hidden file details | photo GPS, owner and device (JPEG, PNG, WebP, TIFF, HEIC); text hidden in PNG; author and company in PDF, Word, Excel and PowerPoint |
| AI tool traces | `CLAUDE.md`, `AGENTS.md`, `.cursor/` and similar notes for AI tools; AI signatures in commit messages; AI tool accounts as commit authors; files that say an AI tool wrote them; notes that call the author "the user" or read like an assistant reporting back |

## When it checks

| | Public repository | Private repository | Marked private-only |
|---|---|---|---|
| `git commit` | stops | stops | reminds |
| `git push` | stops | stops | reminds |
| `open-pushscan check` | lists everything | lists everything | lists everything |
| GitHub Action | stops | stops | stops |

If open-pushscan cannot tell whether a repository is public (no network, not on GitHub, no remote yet), it treats it
as public. Pushes to a folder on this computer, or to a company host listed in `private_hosts` in the settings, only
get reminders.

## Commands

| Command | What it does |
|---|---|
| `open-pushscan setup` | First time: install, find fingerprints, set up team rules |
| `open-pushscan check` | Check this repository right now (uncommitted changes, and commits not pushed yet) |
| `open-pushscan check --history` | Check the whole history |
| `open-pushscan publish-check` | Everything to look at before making a private repository public |
| `open-pushscan allow N` | Stop reporting item N of the last report (asks you to confirm) |
| `open-pushscan mark private-only` | Mark this repository as never public: reminders only from then on (asks you to confirm). Add `owner/name` to mark several at once; `mark normal` undoes it, `mark --list` shows them |
| `open-pushscan status` | See what is installed and checked |
| `open-pushscan uninstall` | Remove it (from git, Claude Code and Codex) |

## Common situations

**Making a private repository public.** Run `open-pushscan publish-check`. It checks the whole history, tells you how
to clean it, and looks at releases, issues, pull requests and the wiki on GitHub. One thing to know: if you rewrite a
repository's history, GitHub still keeps the old commits, readable by anyone who knows the commit id. Push the cleaned
history to a brand-new repository instead of switching the old one to public.

**A repository that will never be public.** Personal notes or a company project, say: run
`open-pushscan mark private-only` once, and commits and pushes only get reminders. The mark is kept on this computer,
not in the repository, so mark it again on another computer. Like allowing, it only works in a terminal you opened
yourself; an AI assistant cannot do it for you.

**Commit messages in English only.** Add this line to `config.ini` in the settings folder, and commit messages with
Chinese, Japanese or Korean text are stopped. It is off by default; `open-pushscan status` shows where the settings
folder is.

```ini
[open-pushscan]
commit_language = en
```

**Short commit subjects.** Add `commit_subject_max = 72` to `config.ini` as well, and a subject line (the first line
of a commit message) longer than 72 characters is stopped; put the details in the body after a blank line. Off by
default.

**Team rules.** Put one name per line in a `.txt` file in a private GitHub repository and give your team read access. Each
person runs `open-pushscan setup --team <address>`; the rules update once a day.

```
# a word: matched as a whole word, upper or lower case
Example Corp
project-falcon
# a regular expression
re:\bEXC-\d{4}\b
```

**Checks on GitHub too.** In a repository, run `open-pushscan setup --github-action`, then commit and push the file it
creates. GitHub then checks every push and pull request, including edits made on the website. Or add it to a workflow
yourself:

```yaml
on: [push, pull_request]
permissions:
  contents: read
jobs:
  open-pushscan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0  # lets it see every commit in the push
      - uses: yu-ken0207/open-pushscan@v0
        with:
          team-rules: ${{ secrets.OPEN_PUSHSCAN_RULES }}  # optional
```

On GitHub it cannot see your computer's names and addresses, so it checks everything else: keys, private IP addresses,
local paths, personal data, AI tool files, and team rules if you save them as a repository secret named
`OPEN_PUSHSCAN_RULES`.

**Projects that use the pre-commit framework.** If a project manages its hooks with [pre-commit](https://pre-commit.com),
add open-pushscan to its `.pre-commit-config.yaml` instead of running `setup` (pre-commit will not install its hooks
while `setup`'s hooks folder is in use):

```yaml
repos:
  - repo: https://github.com/yu-ken0207/open-pushscan
    rev: v0.5.0
    hooks:
      - id: open-pushscan
      - id: open-pushscan-commit-msg
      - id: open-pushscan-pre-push
```

Then run `pre-commit install -t pre-commit -t commit-msg -t pre-push`.

**A repository with its own hooks folder.** Some projects set `core.hooksPath` themselves, which hides open-pushscan.
`open-pushscan status` tells you, and how to connect it.

**Letting an AI assistant write code (Claude Code, Codex).** `setup` adds a check to the settings of Claude Code and
Codex that stops the usual ways around open-pushscan: `--no-verify`, changing `core.hooksPath`, editing the settings folder, and running
`open-pushscan allow` or `uninstall`. It also adds a short note to their instructions (`CLAUDE.md`, `AGENTS.md`): fix
what the report says, and ask you when they think something is a false alarm. For Codex, open it once, type `/hooks`
and trust the open-pushscan check. `open-pushscan status` shows whether they are protected.

**Skipping the check once.** `git push --no-verify` skips every hook. Use it only when you are sure.

## Your settings

Everything stays on your computer (`~/.config/open-pushscan` on Linux and macOS, `%APPDATA%\open-pushscan` on
Windows), never inside a repository:

- `fingerprints.txt`: your fingerprints, the names and network addresses that identify you. Add a line to check one
  more; put `-` in front of a line to stop checking it.
- `rules.txt`: words or patterns you want checked, same format as team rules.
- `allowed.json`: items you allowed with `open-pushscan allow`.

It goes online for one thing only: asking GitHub whether a repository is public, without signing in to your account.

## Requirements

Python 3.9 or newer and git. Tested on Linux and Windows; macOS should work too. No other packages are needed.

## License

Apache-2.0
