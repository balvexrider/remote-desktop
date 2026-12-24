# ADR 0002: The lead agent runs routine work and merges

Status: Proposed. It takes effect when the owner merges the pull request that adds it.
Date: 24 December 2026
Changes: the merge, plan, design and phase gates of the development guide, the guard hook from step 1.4, and the agents' token from step 1.5

## Context

Until now the owner approved every design and plan, signed every phase gate and merged every pull request. The agents' token could not merge, and the guard hook refused every merge command.

On 24 December 2026 the owner asked for merges and other routine work to run without them, to speed up development. They were shown three levels and the risk of each, and chose the widest. The option said that the lead agent also makes design choices and signs off phases, that the owner keeps public releases and the loosening of safety rules, and that wrong turns could be found late. The owner then gave the agents' token write access to the repository contents.

## Decision

1. The lead agent approves designs and plans, signs phase gates G1 to G9 and merges pull requests. Guide section 0.5 lists what stays with the owner.
2. The lead agent merges only when the judge has returned a PASS for the head commit, every check is green and no Critical or High finding is open. A CONDITIONAL PASS is not enough until the judge has confirmed its conditions and returned PASS.
3. The guard hook allows one merge command:

   ```
   gh pr merge N --squash --match-head-commit SHA --author-email 291416253+balvexrider@users.noreply.github.com
   ```

   `N` is the pull request number and `SHA` is the full hash of the commit the judge scored. GitHub refuses the merge if the head has moved. The guard refuses any other option, wrapper, variable or changed `gh` environment, and refuses the command from a helper agent or a review worktree.
4. The guard refuses to merge a pull request that changes the guard, the hook settings, `.github/rulesets/`, `.github/CODEOWNERS` or an agent instructions file. The owner merges those.
5. Independence does not change. The agent that built a change never reviews it, and the judge is always a separate agent.

## Consequences

- Work no longer waits for the owner at each step. The owner gets a short summary after each merge and at each phase gate.
- No person looks at a change before it reaches `main`. A mistake that the reviewers and the judge both miss is found later, and is undone with a revert pull request.
- Until step 1.7 adds required status checks, GitHub does not enforce any check before a merge. The judge, the reviews and the guard are the only barriers, and all three run on the agents' side.
- The guard cannot tell whether a judge has really returned PASS. The lead agent posts the verdict on the pull request before merging, so the owner can check it afterwards.
- The guard is a safety net for well-meaning agents, not a sandbox (step 1.4 evidence record). With the new token permission, an agent that set out to avoid the guard could merge. The rulesets still refuse direct pushes and force pushes to `main`, and new tags, from everyone.
- Changes to the guide itself, to CI workflows and to agent definitions are not blocked by the guard. If one loosens a safety rule, the reviewers and the judge must say so, and the owner decides.

## Alternatives considered

- Keep the owner's merge. Rejected by the owner, because it slows routine work.
- Merge in the owner's signed-in browser. Rejected, because that login has full control of the account.
- GitHub auto-merge. Rejected for now, because no required checks exist yet, so it would merge at once.
- Require an approving review from GitHub. Not possible, because every pull request is opened under the only account, and GitHub does not let authors approve their own pull requests.
