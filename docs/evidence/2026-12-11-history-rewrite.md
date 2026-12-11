# History rewrite before publication

On 11 December 2026 the repository moved to its own GitHub account. Before the move, its history was rewritten so that it holds no personal details of the owner. The owner approved the rewrite and pushed the result.

Every commit changed in the same ways:

- The author and committer are the project identity, `juna`, with the account's private `noreply` address.
- Commit times keep the same moment and are recorded in UTC.
- The AI co-author line was removed from every message. Three messages that named the coding tool were reworded.

Two stored review reports had the owner's home folder replaced with `~/` in file paths: `step-1.4-reviews/development-judge-step-1.4-9e21d10.md` and `step-1.4-reviews/security-auditor-step-1.4.md`. Nothing else in them changed. Every other file is byte for byte the same as before.

After the rewrite, a search of every file in every commit found no real name, personal email address, home folder path or previous account.

Evidence written before the rewrite quotes the old commit hashes. This table gives the new hash for each.

| Old | New | Commit |
|---|---|---|
| `9a9a3cd` | `772bd6d` | chore: initialise repository |
| `0817bc4` | `34413a8` | docs: add the project agent instructions |
| `ed10d5d` | `9aa2380` | chore: add the eleven project agents |
| `e4bfce3` | `f79db94` | docs(guide): give builder agents the Skill tool in appendix A |
| `697ad46` | `ca06f97` | docs: record the plan and approvals for bootstrap steps 1.1 to 1.4 |
| `26abd60` | `24ccf7f` | chore: add the agent guard hooks |
| `74dd8a7` | `62deda3` | fix(guard): close the bypasses and over-blocks the step 1.4 judge found |
| `3443f82` | `9acf788` | fix(guard): block on hook timeout and close the security review's bypasses |
| `41c0dab` | `8379017` | fix(guard): finish the approved fixes the security re-check found incomplete |
| `b31012c` | `561ece0` | fix(guard): catch awk and interpreter commands the re-check found |
| `73f52ab` | `6fe013d` | docs(evidence): record the third security confirmation of the step 1.4 guard |
| `9e21d10` | `b777a84` | docs(evidence): store the step 1.4 review reports |
| `e5b20cd` | `6afedff` | fix(guard): check the command after wrapper options, record the live timeout check |
| `640fd1a` | `206557c` | test(guard): make the dash command-word test reach its rule, store the J1 confirmation |
