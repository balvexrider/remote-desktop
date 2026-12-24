# ADR 0002: The lead agent runs routine work and merges

Status: Proposed. It takes effect when the owner merges the pull request that adds it.
Date: 24 December 2026
Changes: the merge, plan, design and phase gates and stop rule 2 of the development guide, the guard hook from step 1.4, and the agents' token from step 1.5

## Context

Until now the owner approved every design and plan, signed every phase gate and merged every pull request. The agents' token could not merge, and the guard hook refused every merge command.

On 24 December 2026 the owner asked for merges and other routine work to run without them, to speed up development. They were shown three levels and the risk of each, and chose the widest. The option said that the lead agent also makes design choices and signs off phases, that the owner keeps public releases and the loosening of safety rules, and that wrong turns could be found late. The owner then gave the agents' token write access to the repository contents. On the same day they agreed that serious review findings in unmerged work are fixed first and reported afterwards.

## Decision

1. The lead agent approves designs and plans, signs phase gates G1 to G9 and merges pull requests into `main`. Guide section 0.5 lists what stays with the owner.
2. The lead agent merges only when the judge has returned a PASS for the head commit, every check is green and no Critical or High finding is open. A CONDITIONAL PASS is not enough until the judge has confirmed its conditions and returned PASS.
3. The guard hook allows one merge command. It must be the whole command, exactly as written here:

   ```
   gh pr merge N --squash --match-head-commit SHA --author-email 291416253+balvexrider@users.noreply.github.com
   ```

   `N` is the pull request number and `SHA` is the full hash of the commit the judge scored. GitHub refuses the merge if the head has moved.
4. Before it allows that command, the guard asks GitHub about the pull request and checks that:
   - the call comes from the lead session, not from a helper agent or a review worktree
   - the pull request is open, is not a draft, targets `main` and does not come from a fork
   - the head is `SHA`, and the first line under `## Judge verdict` in the description starts with `PASS at` and the hash of that commit, at least seven characters long
   - the running guard and its settings are the ones on `main`
   - no locked file changes. The locked files are everything in a `.claude` folder except `agents/`, `.github/rulesets/`, and any CODEOWNERS, `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` or `.mcp.json`. The owner merges those changes.
5. All other use of `gh` goes through a short list of allowed commands and API writes. Merging any other way, approving, releasing, reading tokens and changing settings are not on it.
6. When a review finds a Critical or High problem in work that is not merged, the lead agent fixes it without waiting for the owner. It tells the owner at once about a Critical finding, and in the next summary about a High one. Guide section 4.3 lists when it still stops.
7. Independence does not change. The agent that built a change never reviews it, and the judge is always a separate agent.

## Consequences

- Work no longer waits for the owner at each step. The owner gets a short summary after each merge and at each phase gate.
- No person looks at a change before it reaches `main`. A mistake that the reviewers and the judge both miss is found later, and is undone with a revert pull request.
- Until step 1.7 adds required status checks, GitHub does not enforce any check before a merge. The judge, the reviews and the guard are the only barriers, and all three run on the agents' side.
- The guard reads the verdict from the description, which the lead agent writes. It catches a mistake, such as a merge before the verdict or after a new commit, but not a false verdict. The judge's report is posted on the pull request, so the owner can check it afterwards.
- The token's write access reopens part of finding H1 of step 1.5, which was closed by making the token read only. GitHub may now accept release changes, branch renames and push protection bypasses from it. The guard refuses those through `gh`, but GitHub does not. The step 1.5 records describe the read only token and are out of date on this point.
- The rulesets do not depend on the guard or the token. They still refuse direct pushes and force pushes to `main`, and new, moved or deleted tags, from everyone.
- The guard is a safety net for well-meaning agents, not a sandbox (step 1.4 evidence record). An agent that set out to avoid it could merge, for example from a script file.
- Changes to the guide itself, to CI workflows and to agent definitions are not locked. If one loosens a safety rule, the reviewers and the judge must say so, and the owner decides.

## Alternatives considered

- Keep the owner's merge. Rejected by the owner, because it slows routine work.
- Merge in the owner's signed-in browser. Rejected, because that login has full control of the account.
- GitHub auto-merge. Rejected for now, because no required checks exist yet, so it would merge at once.
- Require an approving review from GitHub. Not possible, because every pull request is opened under the only account, and GitHub does not let authors approve their own pull requests.
