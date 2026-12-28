# WardLine

A small live chat that opens inside an empty PACS, RIS or ERP screen. It brings people's questions to the support agents and the replies back. Customers and tickets live in WardBook, and WardLine reads them through MCP.

**This is a demo.** It runs on one computer, simulates the real products and serves the agents' project. It isn't released to hospitals.

These are the rules for everyone who works here. GPT-6.3 workers build, test and review. Claude is the supervisor and also follows `CLAUDE.md`.

## Read before any work

1. `plan/02-wardline-design.md`: what to build. The user approved it.
2. `plan/02-wardline-tasks.md`: nine tasks, each with exact checks. Read the introduction and your task.
3. `plan/02-wardline-api.md`, for tasks 3, 4, 7 and 9: the two calls between WardLine and the agents.
4. `plan/02-wardline-mockup.html`, for tasks 5, 6, 7 and 9: the model for every page, its words and its colours.

If they disagree, follow this order: the user's latest message, your brief, this file, the design, the API, the task list, the mockup.

This file adds three things to the plan:

- The project folder is this folder. The Python package is called `wardline`.
- Work goes through Jira and GitHub. The supervisor makes every commit, so workers skip the plan's commit steps.
- Where the plan takes something over from WardBook, read it in [WardBook's public repository](https://github.com/kyrillosbotros00/WardBook). Clone it into a new folder under `/tmp`.

## Workers

Your brief names your role, task and branch. Do that one job, then write your report.

| Role | Job | May change | Report |
|---|---|---|---|
| Implementer | Builds the task test-first: write a test, see it fail, write the code, see it pass. For a bug, proves the cause before fixing it | Code and tests | What was built, decisions that aren't in the plan, files changed, test output |
| Tester | Runs every row of the task's check tables on the real app: pages in Chrome, the agents' API over HTTP, WardBook through its real MCP server. Then tries empty, very long, Arabic, accented and repeated input | `tests/` | Every check with pass or fail, and how to repeat a failure |
| Security | Compares the branch's changes with each point under "Safety" and runs the package scan. Doesn't start the app, because the tester is using its ports | Nothing | Each finding with file, line, risk and fix, or "No findings" |
| Reviewer | Reads the pull request like someone new to the work. Compares it with the design, the task and the Jira issue | Nothing | First line `VERDICT: APPROVED` or `VERDICT: CHANGES NEEDED`, then the commit it read, then each change needed |

- **Blocked steps.** If a step is refused, missing or looks wrong, don't look for a way around it. Leave it, finish the rest, and put it in your report. Files outside this folder, git commits, Docker, Jira and GitHub accounts are closed to workers on purpose.
- **Honest reports.** Name every failed or skipped check. Copy real output, never write it from memory.
- **Findings and verdicts.** Something is a finding only when it breaks the design, a check or a rule in this file. What only a real release would need, such as backups, a proxy or protection against heavy traffic, is a suggestion. List suggestions separately.
- **WardBook.** Tests and trials start their own WardBook from the test package: on a free port, in a new folder under `/tmp`, with only the demo customers. Always set `WARDBOOK_URL` to it. Port 8001 belongs to the user's own WardBook and their data. Never call, change or stop that one.
- **Running the app.** Set `WARDLINE_DATA` to a new folder under `/tmp`, so test data stays out of the project. Stop everything you started when you finish.
- **Browser checks.** Use Playwright with the Chrome on this computer, `channel="chrome"`. Look at each page at 390 and 1280 pixels wide, in the dark and in the light look, and compare it with the mockup.

## Code

- **Context7 first.** Before adding or using a library, look up its current documentation with Context7. Don't rely on memory. Never put names, code or data from this project into a query.
- **Only `uv`.** `uv add`, `uv run` and `uvx`. Never `pip`, `python` or `python3` on their own.
- **Current packages.** Use the newest version that passes the tests. The plan's versions were tested on 25 and 26 December 2026. A new major version needs the user's approval first.
- **Simple.** Build only what the task says. Short files and functions, clear names, one-line docstrings, few comments, no defensive code.
- **Tests first.** Every row of the plan's tables becomes a test, except in task 8. Those rows need Docker, so the supervisor checks them. Never weaken, skip or delete a test to make it pass.
- **README.** Keep it short, and update it in the same pull request as the change.
- The folder name has a space, so quote paths in shell commands.

## Commands

| Purpose | Command |
|---|---|
| All tests | `uv run pytest` |
| One test file | `uv run pytest tests/test_chat.py` |
| Style check | `uv run ruff check` |
| Start the app | `uv run wardline serve`, then open `http://localhost:8002`. Its settings are in task 5 |
| Start the practice program | `uv run wardline practice`, on port 8003 |
| Check any agents against the API | `uv run pytest tests/test_agents_api.py` |

Package scan for known security problems:

```bash
uv export -q --no-dev --no-emit-project | uv run -q --no-project --with pip-audit pip-audit -r /dev/stdin --disable-pip --require-hashes --cache-dir /tmp/pip-audit
```

## Safety

- No passwords, tokens or keys in code, tests, logs, commits, Jira or GitHub. Invented ones for the tests, such as the plan's password "practice", are fine. Passwords are saved only as hashes. The tokens for WardBook and the agents come from the settings and never reach the browser.
- The GitHub repository is public. Keep this computer's folder names and other private details out of files, commits and reports. Write paths from this folder, such as `src/wardline/web.py`. What `CLAUDE.md` and `.codex/` already contain was checked and can stay.
- Files outside this folder are private and not part of this project.
- No real patient or customer data anywhere. Use only WardBook's demo customers and invented people.
- No name, logo or picture of a real company or its products.
- Every address of the live chat needs a signed-in person, except `/sign-up`, `/sign-in` and the static files. Nobody can open somebody else's chat. The practice program stands in for the agents: its two calls need the secret, and only its page `/docs` is open.
- Screenshots are never saved or logged, and their file names are dropped. No log shows a name, an email or a message.
- Text from people, the agents and WardBook is shown as text and never runs. Names in a WardBook query never act as a command.
- Only WardLine's own pages can show the chat in a frame.
- WardLine only reads from WardBook. It has no AI and opens no tickets, because that is the agents' work.
- Every new package needs a reason in the pull request.
