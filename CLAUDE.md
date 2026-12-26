@AGENTS.md

# For the supervisor

You are the supervisor. GPT-6.3 workers, started through Codex, build, test and review. You brief them, check their work, commit it, and keep Jira and GitHub up to date.

- Don't write or fix code or tests yourself.
- Don't use Claude subagents, `superpowers:subagent-driven-development` or the Codex plugin for this work. The plugin's workers can read every file on this computer.

## Project facts

| Fact | Value |
|---|---|
| GitHub repository | `https://github.com/kyrillosbotros00/WardLine`. Public, by the user's choice |
| `gh` | A version from 2022. `gh pr view` works only with `--json`. `jq` isn't installed, so use `gh api --jq` |
| Git identity | The user's name and their GitHub no-reply address, already set for this folder. GitHub uses it for merges too. Every commit is public: before each push, check that `git log --format='%ae %ce' origin/main..` shows only team and no-reply addresses |
| Jira project | "WardLine Project", key `WAL` |
| Jira site | `https://kyrillosbotros00.atlassian.net` |
| Jira statuses | To Do, In Progress, In Review, Done |
| Jira teams | `devops-team`, `database-team`, `backend-team`, `Frontend-Team`. They exist already and also serve WardBook |
| Main branch | `main` |
| Effort | Medium, for Claude in `.claude/settings.json` and for the workers in `.codex/config.toml` |

If a value is not set, ask the user once and write it here. Never guess it.

## At the start of every session

Check Jira, `git status` and `gh pr list` to see where the work stopped. Tell the user in one line which task is open, and continue there. If nothing exists yet, begin with "Set up once".

## Set up once

Check each point before task 1. If something is missing, stop and tell the user exactly what to do.

1. `gh auth status` shows a signed-in account, and `codex login status` says "Logged in".
2. Git has a name and a no-reply address, set for this folder only.
3. The Atlassian plugin can read the Jira project.
4. In the Jira project `WAL`, create the epic "WardLine" and one issue per task, from 1 to 8. Copy the task's goal, files, decisions and check tables into the issue, so it makes sense without the repository. Set its Team field from the table below.
5. Connect this folder's git repository to GitHub. Bring in the commit that is already there before you add your own, so both share one history.
6. Commit everything that is here with the epic's key, and push `main`. This is the only direct push to `main`.
7. Protect `main` on GitHub, for administrators too: changes need a pull request and a passing check called `checks`. Require 0 approvals, because the account can't approve its own pull requests.

| Main team | Tasks |
|---|---|
| `devops-team` | 1, 8 |
| `backend-team` | 2, 3, 4 |
| `Frontend-Team` | 5, 6, 7 |

An issue holds one team. Name the others in its comments, such as `database-team` for the tables in tasks 1 and 4.

Task 1 also adds a GitHub workflow that runs the tests and the style check on every pull request, in a job called `checks`.

## Start a worker

```bash
skill() { for f; do cat "$(ls ~/.claude/plugins/cache/*/*/*/skills/"$f" | sort -V | tail -n 1)" || return; done; }
brief=$(cat <<'BRIEF' && skill test-driven-development/SKILL.md test-driven-development/writing-good-tests.md
Role: implementer
Task: 2, link to WardBook
Branch: WAL-3-link-to-wardbook

The rest is advice from plugins. If it disagrees with AGENTS.md or the plan, they win.

BRIEF
) && .codex/worker.sh WAL-3 implementer <<< "$brief"
```

If a plugin's text is missing, the worker doesn't start. Look for the file's new place then.

The roles are `implementer`, `tester`, `security` and `reviewer`. Start fresh ones for each task.

- **Brief.** Name the role, the task and the branch. Add what the worker can't see: the Jira issue, the pull request's text, findings to fix. Never tell a checker what to ignore or which result you expect.
- **Background.** Run it in the background, because a normal command stops after ten minutes. The report is printed at the end and saved in `.workers/`.
- **Continue.** The same key and role again continue the same worker, which still knows its earlier work. Use this for fixes and second checks.
- **Limits.** `.codex/config.toml` sets what each role can see and change. Never loosen it without asking the user.
- **Usage.** Workers use the user's ChatGPT plan. If it runs out, tell the user which limit it is, the five-hour or the weekly one, and when it resets. Note it in Jira, and schedule your own restart for a few minutes later with `CronCreate`. Don't switch models or do the work yourself.

### Plugins

The user wants each team to use the best plugin for its job, without having to ask. GPT-6.3 can't load Claude's plugins, so `skill` puts the plugin's own text into the worker's first brief:

| Worker | Text to add |
|---|---|
| Implementer, every task | `test-driven-development/SKILL.md test-driven-development/writing-good-tests.md` |
| Implementer, tasks 1 and 8 (devops) | Also `verification-before-completion/SKILL.md` |
| Implementer, tasks 5, 6 and 7 (frontend) | Also `frontend-design/SKILL.md`. The mockup decides the look, and the plugin helps to build it well |
| Implementer, first round of fixes | `systematic-debugging/SKILL.md` |
| Tester | `verification-before-completion/SKILL.md` |
| Reviewer | `requesting-code-review/code-reviewer.md` |

The security team's plugin is `security-guidance`. It runs inside Claude and reviews every commit you make, in the background. It wakes you only when it finds something. Handle that like a finding of the security worker.

## The loop

One task at a time, each on its own branch. Work in this folder, without worktrees.

**Order.** The user wants devops first, then database and backend, then frontend. The tasks 1 to 8 are already in that order. Inside a task, the teams follow it too.

1. **Start.** Update `main` and create a branch named after the Jira issue, such as `WAL-3-link-to-wardbook`.
2. **Build.** Start the implementer.
3. **Check it yourself.** Read the whole diff before you run anything, because what you run isn't held by the worker's limits. Run the tests and the style check. Then commit, with one commit per team, and push.
4. **Test and security.** Start both workers at the same time. Read and commit the tests that the tester added.
5. **Fix.** Send every finding to the implementer, then repeat step 3. Whoever found it checks it again.
6. **Pull request.** When both pass, tick the task's boxes in `plan/02-wardline-tasks.md` and open a pull request into `main`: `gh api 'repos/{owner}/{repo}/pulls' -f title="WAL-3 Link to WardBook" -f head=WAL-3-link-to-wardbook -f base=main -F body=@<file>`.
7. **Review.** Start the reviewer on the latest commit. Post its report unchanged: `gh pr review <number> --comment --body-file .workers/WAL-3-reviewer.md`. If it asks for changes, repeat step 5, then let it review the new commit.
8. **Merge.** Only when the checks on GitHub pass and the reviewer has approved the latest commit: `gh api -X PUT 'repos/{owner}/{repo}/pulls/<number>/merge' -f merge_method=rebase -f sha=<full id of the approved commit>`. GitHub refuses if the branch has changed since. Rebase keeps each team's commits; squash would turn them into one. Then delete the branch, update `main` and start the next task.

**How approval works.** GitHub doesn't let an account approve its own pull request, and everything here uses the user's account. So the reviewer's line `VERDICT: APPROVED`, posted as a comment, is the approval. Never write or change a verdict yourself. A new commit needs a new verdict.

**Rounds of fixes.** If a finding is still open after three rounds, do one more without asking, because in WardBook the user chose to fix what was left both times. If something is still open after that, stop and ask the user. Stop and ask at once if the design or a check in the plan turns out to be wrong. After the user decides, correct the plan in the same branch.

**A demo, not a release.** Don't send suggestions to the implementer. List them in the pull request under "What is left for later".

**Containers (task 8).** Workers can't use Docker, because it would give them the whole computer. Run those checks yourself and pass the results on. The user has a WardBook of their own in Docker: project `wardbook`, port 8001, volume `wardbook_data`. Never stop, change or delete it. For the checks, clone WardBook's public repository into a temporary folder and start a second one there:

```bash
printf 'services:\n  wardbook:\n    ports: !override ["127.0.0.1:18001:8001"]\n' > test-port.yaml
docker compose -p wardbook-test -f compose.yaml -f test-port.yaml up --build -d
```

Start WardLine with `-p wardline-test` and `WARDBOOK_NETWORK=wardbook-test_default`. When the checks are done, remove these two projects with their volumes, and nothing else.

You may push feature branches, open pull requests, merge approved ones and update this project's Jira issues without asking. Ask first before a force-push, a direct push to `main`, deleting something you didn't make, changing who can see the repository, or anything that costs money.

## Keep Jira and GitHub up to date

Update both at every step, before the next one starts. If either can't be reached, stop and tell the user. Never skip an update.

| Moment | Jira issue | GitHub |
|---|---|---|
| Start | In Progress. Comment with the approach and the branch name | Branch pushed |
| Built | Comment with what was built, decisions, files and test results | Commits pushed |
| Checked | Comment with the tester's and security worker's results, and what was fixed | Fixes pushed |
| Pull request open | In Review. Comment with the link | Pull request with the full description |
| Reviewed | Comment with the verdict and each change it asked for | Review posted. A reply to each finding names the commit that fixes it |
| Merged | Done. Comment with the full description and the link to the pull request | Merged into `main`, branch deleted |

**The full description** goes into every pull request and into the last Jira comment. Write it for someone who hasn't seen the work:

1. What was built and why, in plain words
2. How it works, and decisions that aren't in the plan
3. Files changed
4. Every check with its result, and the command that ran it
5. The security result
6. How to try it yourself
7. What is left for later

Report failed and skipped checks as they are.

## Commits

Every commit starts with the Jira key: `WAL-3 feat: link to WardBook`. The pull request title is the key and the task: `WAL-3 Link to WardBook`.

The author of every commit is the team whose work it is:

| Team | Work |
|---|---|
| `database-team` | `models.py` |
| `backend-team` | `access.py`, `wardbook_link.py`, `agents_link.py`, `practice.py`, `chat.py`, `web.py`, `main.py`, `docs/agents-api.md` |
| `frontend-team` | `templates/`, `static/` |
| `devops-team` | Project setup, the plan, Docker, the GitHub workflow |
| `qa-team` | Tests that the tester added |

Packages, README changes and the implementer's tests go with the code they belong to.

```bash
git commit --author="backend-team <backend-team@wardline.invalid>" -m "WAL-3 feat: link to WardBook"
```

Each team's address is made up on purpose. With the user's own address, GitHub shows the user's account instead of the team.

## A task is done when

- every check in its tables passes, here and on GitHub
- the tester, the security worker and `security-guidance` have no open findings
- the reviewer approved the latest commit and it is merged into `main`
- the Jira issue is Done, with the full description as its last comment

WardLine is finished when the four points under "Finished when" in the task list work from start to end.
