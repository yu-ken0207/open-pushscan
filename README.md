# open-pushscan

**English** | [繁體中文](README.zh-TW.md)

Before your code goes public, open-pushscan checks it for anything that tells people who you are, which computer you
use, or what is internal to your organisation, and for passwords and keys. If it finds something, it stops the
commit or push and tells you, in plain words, what it found, why it matters and how to fix it.

It works out your computer's names and addresses by itself, so there is nothing to configure.

## Get started

```
pip install git+https://github.com/yu-ken0207/open-pushscan
open-pushscan setup
```

That's it. Commit and push as usual; you only hear from open-pushscan when something is wrong.

`setup` does four things: protects every repository on this computer (including ones you clone later), finds your
fingerprints and shows them to you, asks whether you want to connect team rules (press Enter to skip), and, if you use
Claude Code or Codex, stops them from going around the checks (see below).

> `open-pushscan` not found? (Common on Windows, where pip may put it in a folder that is not on PATH.) Use
> `python -m open_pushscan` instead, for example `python -m open_pushscan setup`. open-pushscan's own messages already
> show the form that works on your computer.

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

- **Fix it**, then commit again.
- **It's fine?** `open-pushscan allow 1` (use the number from the report). It asks you to confirm and only works in
  your own terminal, so an AI assistant cannot allow things for you. You can also add `open-pushscan: allow` to the end
  of that line; every commit then lists such lines as a reminder, so you notice one you did not add.
- **Pushing to a private repository?** You get the same list as a reminder, but nothing is stopped.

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
| AI tool files | `CLAUDE.md`, `AGENTS.md`, `.cursor/` and similar notes for AI tools, AI signatures in commit messages |

## When it checks

| | Public repository | Private repository |
|---|---|---|
| `git commit` | stops | reminds |
| `git push` | stops | reminds |
| `open-pushscan check` | lists everything | lists everything |
| GitHub Action | stops | stops |

If open-pushscan cannot tell whether a repository is public (no network, not on GitHub, no remote yet), it treats it
as public.

## Commands

| Command | What it does |
|---|---|
| `open-pushscan setup` | First time: install, find fingerprints, connect team rules |
| `open-pushscan check` | Check the current repository now (uncommitted changes and unpushed commits) |
| `open-pushscan check --history` | Check the whole history |
| `open-pushscan publish-check` | Everything to look at before making a private repository public |
| `open-pushscan allow N` | Stop reporting item N of the last report (asks you to confirm) |
| `open-pushscan status` | See what is installed and checked |
| `open-pushscan uninstall` | Remove it (from git, Claude Code and Codex) |

## Common situations

**Making a private repository public.** Run `open-pushscan publish-check`. It checks the whole history, tells you how
to clean it, and looks at releases, issues, pull requests and the wiki on GitHub. One thing to know: if you rewrite a
repository's history, GitHub still keeps the old commits, readable by anyone who knows their id. Push the cleaned
history to a brand-new repository instead of switching the old one to public.

**Team rules.** Put one name per line in a `.txt` file in a private GitHub repository and give your team access. Each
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

On GitHub it cannot see your computer's names and addresses, so it checks everything else: keys, private addresses,
local paths, personal data, AI tool files, and team rules if you save them as a repository secret named
`OPEN_PUSHSCAN_RULES`.

**A repository with its own hooks folder.** Some projects set `core.hooksPath` themselves, which hides open-pushscan.
`open-pushscan status` tells you, and how to connect it.

**Letting an AI assistant write code (Claude Code, Codex).** `setup` adds a check to them that stops the usual ways
around open-pushscan: `--no-verify`, changing `core.hooksPath`, editing the settings folder, and running
`open-pushscan allow` or `uninstall`. It also adds a short note to their instructions (`CLAUDE.md`, `AGENTS.md`): fix
what the report says, and ask you when they think something is a false alarm. For Codex, open it once, type `/hooks`
and trust the open-pushscan check. `open-pushscan status` shows whether they are protected.

**Skipping the check once.** `git push --no-verify` skips every hook. Use it only when you are sure.

## Your settings

Everything stays on your computer (`~/.config/open-pushscan` on Linux and macOS, `%APPDATA%\open-pushscan` on
Windows), never inside a repository:

- `fingerprints.txt`: names and addresses that identify you. Add a line to check more; put `-` in front of a line to
  stop checking it.
- `rules.txt`: your own words or patterns, same format as team rules.
- `allowed.json`: items you allowed with `open-pushscan allow`.

The only thing sent over the network is a question to GitHub (without signing in) about whether a repository is public.

## Requirements

Python 3.9 or newer and git. Tested on Linux and Windows; macOS should work too. No other packages are needed.

## License

Apache-2.0
