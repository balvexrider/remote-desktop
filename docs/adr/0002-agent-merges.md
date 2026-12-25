# ADR 0002: The lead agent runs routine work and merges

Status: Accepted by the owner when they merge pull request 5, which adds it. Proposed until then.
Date: 24 December 2026
Changes: the merge, plan, design and phase gates, stop rules 1 to 3 for work that is not merged, and the handling of Medium findings in the development guide, its rule on copyleft tools, the guard hook from step 1.4, and the agents' token from step 1.5

## Context

Until now the owner approved every design and plan, signed every phase gate and merged every pull request. The agents' token could not merge, and the guard hook refused every merge command.

On 24 December 2026 the owner asked for merges and other routine work to run without them, to speed up development. They were shown three levels and the risk of each, and chose the widest. The option said that the lead agent also makes design choices and signs off phases, that the owner keeps public releases and the loosening of safety rules, and that wrong turns could be found late. The owner then gave the agents' token write access to the repository contents. On the same day they agreed that serious review findings in unmerged work are fixed first and reported afterwards.

## Decision

1. The lead agent approves designs and plans, signs phase gates G1 to G9 and merges pull requests into `main`. Guide section 0.5 lists what stays with the owner. A fresh subagent checks each design and each plan before the lead agent approves it, because the lead agent often wrote them. If the subagent objects, the lead agent settles the point and the subagent confirms it, or the owner decides.
2. The lead agent merges only when the judge has returned a PASS for the head commit, every check is green and no Critical or High finding is open. A CONDITIONAL PASS is not enough until the judge has confirmed its conditions and returned PASS.
3. The guard hook allows one merge command. It must be the whole command, exactly as written here:

   ```
   gh pr merge N --squash --match-head-commit SHA --author-email 291416253+balvexrider@users.noreply.github.com
   ```

   `N` is the pull request number and `SHA` is the full hash of the commit the judge scored. GitHub refuses the merge if the head has moved.
4. Before it allows that command, the guard asks GitHub about the pull request and checks that:
   - the call does not come from a review worktree or from a helper agent that Claude Code identifies
   - the pull request is open, is not a draft, targets `main` and does not come from a fork
   - the head is `SHA`, the description has one heading for the judge's verdict, `## Judge verdict`, and the line under it is `PASS at` and the hash of that commit, at least seven characters long, with nothing after it but the score
   - GitHub reports the checks of that commit as green, or no check has run
   - the running guard and its settings are the ones on `main`
   - no locked file changes, either in the pull request or in what the merge does to `main`.
5. The owner merges every pull request that changes a locked file. The owner chose this list on 24 December 2026, after three reviewers found that the lead agent could otherwise merge changes to its own checks:
   - everything in a `.claude` folder, and any `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` or `.mcp.json`
   - `docs/development-guide.md` and `docs/adr/`
   - `.github/rulesets/`, `.github/workflows/`, `.github/actions/` and any CODEOWNERS file
   - `justfile` and `deny.toml` (also with a dot in front), `.gitleaks.toml`, `.gitleaksignore` and `.pre-commit-config.yaml`.

   Step 1.6 added these, because each one decides whether a check passes:
   - `rust-toolchain` and `rust-toolchain.toml`, `rustfmt.toml` and `clippy.toml` (also with a dot in front), `deny.exceptions.toml` (also with a dot in front), and everything in a `.cargo` folder
   - `.gitattributes`, which can hide a file from tools that read changes through git, and everything in a `.githooks` folder
   - `tools/checks.py`, `tools/test_checks.py`, `tools/netem/tests/dependents.rs` and `docs/toolchains.md`
   - `build.rs` in any folder. Cargo runs it without being told to, before the lint and the tests, and it can switch off the lint for its crate.

   `Cargo.toml` files are an exception, which the owner agreed to on 25 December 2026. Such a file can switch a check off, but nearly every new crate and dependency changes one, so the lead agent may merge it. In return `just manifests`, whose code is in the locked `tools/checks.py`, refuses every key that is not on its list. A new key on that list needs the owner's merge.

   The exception ends where a check gets weaker. A change that leaves a crate, a test or a file out of a check still weakens a gate, so the owner merges it, whichever file it is in. The quarantine of a flaky test under guide section 2.7 is not meant. The correctness reviewer looks for that in `members`, `exclude` and the dev, build and target dependency tables of a `Cargo.toml`, in a crate that moves to `spikes/`, and in new `allow`, `ignore` and `skip` attributes in the source.

   Steps 1.7 and 4.10 add any other file that decides whether a check passes.
6. All other use of `gh` goes through a short list of allowed commands and API writes. Merging any other way, approving, releasing, reading tokens, changing settings and deleting comments are not on it. The one GraphQL change on the list resolves a review thread. Only the lead agent uses it, after the reviewer who opened the thread has confirmed the fix, and never on a thread the owner opened.
7. When a review finds a Critical or High problem in work that is not merged, the lead agent fixes it without waiting for the owner. It tells the owner at once about a Critical finding, and in the next summary about a High one. The same applies when a test or CI check fails, or the judge returns FAIL or NOT VERIFIED, on work that is not merged. Guide section 4.3 lists when the lead agent still stops and asks.
8. A Medium finding that is not about security may stay open without asking the owner first. It needs a reason, a target step and the judge's agreement, and the summary to the owner lists it. The owner agreed to this and to the rule on failed checks on 24 December 2026. Leaving a security weakness open stays with the owner, whatever its severity.
9. If the lead agent's own latest merge breaks `main`, it may undo that merge without waiting. Guide section 2.10 says when `main` counts as broken. The undo must be the exact reverse of that merge, confirmed by a fresh reviewer and the judge, and it uses the same merge command. The lead agent tells the owner at once, and waits for them before it tries the change again. An undo that would bring back a security weakness waits for the owner. The owner agreed to this on 24 December 2026.
10. A tool under a copyleft licence may run on development machines and in CI. Nothing from it goes into the product (guide section 2.5).

The agent that built a change still never reviews it, and the judge is always a separate agent. What changes is that no person approves routine designs, plans and merges.

## Consequences

- Most work no longer waits for the owner. A step that changes a locked file still does, for example each Phase 2 step that writes an ADR. The owner gets a short summary after each merge and at each phase gate.
- No person looks at most changes before they reach `main`. A mistake that the reviewers and the judge both miss is found later.
- Until step 1.7 adds required status checks, GitHub does not enforce any check before a merge. The judge, the reviews and the guard are the only barriers, and all three run on the agents' side.
- The guard reads the verdict from the description, which the lead agent writes. It catches a mistake, such as a merge before the verdict or after a new commit, but not a false verdict. The lead agent also posts the judge's report, so after each merge a fresh subagent compares that report with what the judge returned in the session.
- The token's write access reopens part of finding H1 of step 1.5, which was closed by making the token read-only. GitHub documents that Contents write also covers release changes, repository dispatch events, and creating and deleting git refs. The guard refuses those through `gh`, but GitHub does not. The token is reviewed again before `main` deploys to staging (step 4.9) and before the first public release.
- The rulesets do not depend on the guard or the token. They still refuse direct pushes and force pushes to `main`, and new, moved or deleted tags, from everyone.
- The guard is a safety net for well-meaning agents, not a sandbox. An agent that set out to avoid it could merge, for example from a script file. So could an agent misled by text from a web page, a dependency or a log. That is the realistic case, and the rule that outside text is data is the main protection against it.
- The repository is public, so a wrong merge is public at once and cannot be taken back. ADR 0001 chose server-side rulesets because a guard on the agents' side is not enough on its own. For the conditions of a merge, this decision relies on that guard until step 1.7.

### Threat model update

This replaces the matching rows of the note in the [step 1.5 evidence record](../evidence/2026-12-11-step-1.5-repository-protection.md). The row on information disclosure adds to the one there and does not replace it.

| Threat | How it could happen | What stops it | What is still open |
|---|---|---|---|
| Spoofing | A helper agent or another session acts as the lead agent | The guard refuses merges from helper agents that Claude Code identifies. Agents do not start other sessions | GitHub sees one account for the owner and every agent |
| Tampering | An unjudged change reaches `main` | The rulesets force a pull request. The guard checks the verdict, the head commit, the checks and the locked files | The verdict is text that the lead agent writes. Release changes are refused only by the guard |
| Tampering | A change that the lead agent may merge weakens a check | The locked list, and `just manifests` for `Cargo.toml` files | Source files can silence a lint or a test. The correctness reviewer looks for that |
| Repudiation | Nobody can show who merged or on what verdict | The judge's report on the pull request, the record of each merge and the summary to the owner | One account, and reports can be edited later |
| Information disclosure | A secret is committed and becomes public | The pre-commit hook, the scan of the whole history and GitHub's push protection | What the scan cannot read: fonts, images other than SVG, and the other limits in the plan of step 1.6 |
| Elevation of privilege | A build script, macro or test of a dependency runs during a check, with the user's rights | Each new dependency is reviewed. `just deps` refuses unknown sources and known advisories before `just check` builds anything | Anyone who builds before that check runs the code, and so does the pre-commit hook. Such code can use the agents' token and signing key, which are on the same computer, and can change the installed tools and the checks that run after it |
| Elevation of privilege | Text from outside misleads an agent into merging or releasing | The rule that outside text is data, the interaction limits and the guard | A misled agent may use a route the guard cannot read. GitHub does not stop a merge |

### Known limits of the guard

The owner agreed on 24 December 2026 that the limits of this setup may be public, and approves the text of this section by merging pull request 5. Two were named to them: the token could change releases with only the guard in the way, and the lead agent writes the verdict into the pull request. The others:

- The definition of the judge is in the owner's own agent folder, outside this repository, so the guard cannot lock it. Guide section 0.5 reserves changes to it to the owner.
- It knows `git`, `gh` and the common ways to reach GitHub by HTTP. Another program that uses the stored login gets past it, and GitHub would accept its merge.
- It does not read script files, code given to an interpreter on standard input, or the tools of browser and other extensions.
- It cannot always work out a name or value that the shell computes while it runs, and it knows only a short list of programs that run other programs.
- It knows the usual commands that change files. A formatter or another tool that edits files in place can still change the running guard in the main checkout. Every merge is then refused, because the guard no longer matches `main`.
- In its own folders it refuses `curl` and `wget` downloads that choose their own file name. Elsewhere it does not read every form of such a download, so a file whose name looks like a key can be saved.
- Contrived shell forms can still hide a command from it. The exact forms are kept in the private record.
- It refuses some harmless commands, such as a sum with `<<`, the zsh pattern `(#q...)`, a `case` inside a substitution, and some `[[ ... ]]` tests and arrays.
- A very long command, or a merge check on a slow connection, can take longer than the hook's 15 second timeout. The call is then blocked without a useful message.
- The hook covers the Bash tool. According to its documentation, Claude Code also sends commands of the Monitor tool to a Bash hook from version 2.1.314, so agents use at least that version. PowerShell is not in the hook's settings yet, and must be added before any work on Windows. If git changes line endings there, the running guard no longer matches `main` and every merge is refused.

The list in the [step 1.4 record](../evidence/2026-12-11-step-1.4-hook-demo.md) is history. This change closes its limits on heredocs, on `flock` and `watch`, on `git stash pop` in the main checkout, and on `gh repo edit`, `gh workflow run`, ruleset changes and agent definitions. The limits there that are not named as closed, here or in that record, still apply.

## Going back

The owner can end this at any time, in this order:

1. The owner tells the lead agent to stop merging.
2. The owner sets the agents' token to Contents read in the browser. GitHub then refuses merges by agents, whatever the guard does.
3. The owner merges a pull request that makes the guard refuse every merge command and puts the owner's approvals back in the guide and `CLAUDE.md`. It keeps the other changes made here, such as the new reader and the shorter list of `gh` commands.
4. A new ADR replaces this one.
5. The lead agent tries the merge command, and shows that the guard refuses it because agents no longer merge.

## Design review

The questions of the `grilling` skill, answered on 24 December 2026. The owner answered those marked Owner in chat. The lead agent answered the others. A fresh subagent with the `mentor` skill checked all of it and asked for changes: two answers claimed too much, the undo was wider than the owner had agreed, the way back would have removed useful fixes, and nothing said what happens when the check disagrees with the lead agent. All of them are made in this version.

| Question | Answer | By |
|---|---|---|
| How much may the lead agent decide alone? | Nearly everything. The owner keeps public releases and the loosening of safety rules | Owner |
| Why give the token write access instead of merging in the owner's browser? | The browser login controls the whole account. The token covers one repository and cannot change settings | Owner |
| Who merges a change to the rules or the checks? | The owner, for every file in decision 5 | Owner |
| May a broken `main` be repaired at night? | Yes, by an exact undo of the lead agent's own latest merge | Owner |
| May the limits be public? | Yes | Owner |
| What if the lead agent writes a false verdict? | Nothing technical stops it, and the owner cannot see it from the report and the summary, because the lead agent writes both. Required checks in step 1.7 catch broken code, not a false verdict. So soon after each merge, while the session record still exists, a fresh subagent compares the posted report with what the judge returned, and the owner can do the same | Lead |
| What if an agent is misled by outside text? | See the threat model update. It could merge, change step branches, change releases once they exist, and publish something that cannot be taken back. The browser extension is a wider risk than the token, because the owner is signed in there as admin (guide section 2.10). From step 4.9 a merge also reaches staging. The token is reviewed before that step and before the first release | Lead |
| What shows that this was the wrong choice? | One merge without a judge's PASS, two undone merges in one phase, or one Critical or High defect found after its merge. The gate record of each phase counts these, the judge checks the counts, and if one is reached the owner decides whether this continues | Lead |
| What if the independent check disagrees with the lead agent? | The point is settled and the checker confirms it, or the owner decides | Lead |
| May work go on after a failed check? | Yes, if it is not merged. The lead agent fixes it, repeats the checks and reports it | Owner |

## Alternatives considered

- Keep the owner's merge. Rejected by the owner, because it slows routine work.
- Merge in the owner's signed-in browser. Rejected, because that login has full control of the account.
- GitHub auto-merge. Rejected, because no required checks exist yet and because it would skip what the guard checks at the moment of the merge.
- Require an approving review from GitHub. Not possible, because every pull request is opened under the only account, and GitHub does not let authors approve their own pull requests.
