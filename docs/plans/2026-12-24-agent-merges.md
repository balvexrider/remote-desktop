# Plan: the lead agent runs routine work and merges

A guide change under section 0.4 that also changes the guard hook, so it follows section 3.1. It is separate from the numbered Phase 1 steps. The decision is in [ADR 0002](../adr/0002-agent-merges.md).

## Goal and acceptance criteria

1. ADR 0002 records the decision, its limits and its risks.
2. The guard allows exactly the merge command in ADR 0002, under the conditions listed there. Every other merge, approval and release command is refused. Each rule has a test that fails without it.
3. Guide section 0.5 lists what stays with the owner, and no other part of the guide, the agent instructions file or the agent definitions contradicts it.
4. No review, test, budget or stop rule is removed. What is loosened is listed in ADR 0002: the gates, stop rules 1 to 3 for work that is not merged, the handling of Medium findings and the rule on copyleft tools.
5. The guide puts step 1.11 before step 1.6, allows GPL tools that are only run during development, and fixes the two wording gaps the judge found in pull request 4.

## Simplicity ladder

The guard already parses commands and runs `git`. The change stays in that file and adds no dependency. Comparing the whole merge command with one exact text is simpler and safer than checking its parts, and a short list of allowed `gh` commands replaces a growing list of banned ones. The reviews showed that the guard read a command in several passes that could disagree, so one reader replaces them. It is the largest part of the change.

## Tasks in order

| # | Task | Who | Test or check |
|---|---|---|---|
| 1 | Merge tests, then the rule | Lead | `python3 .claude/hooks/test_guard.py` |
| 1a | Rewrite of the part of the guard that reads shell commands, after the first correctness review stopped the work | Lead | Its own tests, deliberate breaks of each rule, and random commands compared with what zsh and bash really run |
| 2 | ADR 0002 with its design review and threat model update, guide version 1.7 and the agent instructions file | Lead | Search for every rule that names the owner |
| 3 | Reviews: correctness, `security-auditor`, the `security-review` skill, `architecture-reviewer`, maintainability, platform | Fresh reviewers | Section 3.1, stage H |
| 4 | Judge | `development-judge` | Appendix D |
| 5 | Merge | Owner | |
| 6 | After the merge, a helper agent tries the merge command with a commit that does not exist, and the live guard refuses it | Lead | The refusal names helper agents |

## Risks and stop conditions

- The guard is loosened, so a mistake here matters more than elsewhere. Stop if any reviewer finds a way to merge with an ordinary command that the ADR does not allow.
- The owner merges this pull request, because it changes the guard.

## Approvals

The owner chose this level of autonomy, the order of steps 1.11 and 1.6, the rule for GPL tools and the change to stop rule 2 for review findings on 24 December 2026. The first correctness review stopped the work. The owner agreed the same day that the guard could be fixed in this pull request. The rewrite of its reader followed from that, and the owner has not approved it separately. After the second round of reviews they chose the locked files, allowed the exact undo of a merge, and agreed to publish the limits in ADR 0002. After the independent check of the ADR they agreed that work that is not merged may continue after a failed check, and that a Medium finding that is not about security may wait if the judge agrees. The owner approves the result by merging the pull request.
