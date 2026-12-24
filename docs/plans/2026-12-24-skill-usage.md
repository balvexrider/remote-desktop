# Plan: usage rules for the development skills

A guide change under section 0.4, carried out with the section 3.2 workflow. It is separate from the numbered Phase 1 steps.

## Goal and acceptance criteria

Agents use Superpowers, Ponytail and UI UX Pro Max in one consistent way that keeps every existing gate.

1. The research is stored in `docs/specs/` with a source for each claim.
2. Guide section 1.7 says when each skill pack is used, who uses it, and which project rule wins where they differ.
3. Section 1.7 says how a new or updated skill is checked before use.
4. The interface builders may load UI UX Pro Max, and the agent instructions file points every agent to section 1.7.
5. No gate, review, stop rule or budget becomes weaker.

## Tasks in order

| # | Task | Who |
|---|---|---|
| 1 | Research the three packs in their repositories and on X, and test the installed copies | Lead |
| 2 | Write section 1.7 and update the guide sections that refer to these skills | Lead |
| 3 | Update the agent definitions, their template and the agent instructions file | Lead |
| 4 | Review for consistency with the rest of the guide | `development-judge` |
| 5 | Approve and merge | Owner |

## Risks and stop conditions

- Step 1.5 also changes the guide. This branch merges after pull request 2, and the lead resolves the version lines by merging `main` into the branch.
- Updating the installed packs affects the owner's other projects, so it is left to the owner.
- Stop if the review finds that a rule here weakens a gate.

## Approvals

The owner asked for this work and approved the result, guide version 1.6, on 24 December 2026. Three small corrections made after that approval are approved when the owner merges pull request 4: High findings are fixed before the next task, unfixed security weaknesses are tracked privately, and commit messages for a security fix do not explain the vulnerability.
