# ADR 0001: Publish the repository on GitHub's free plan

Status: Accepted
Date: 11 December 2026
Approved by the owner on 11 December 2026, after `security-auditor` raised the risks below (finding M4 of the first step 1.5 review).
Step: 1.5 repository protection ([plan](../plans/2026-12-11-step-1.5-repository-protection.md))

## Context

Guide section 2.10 requires `main`, `release/*` and release tags to be protected by GitHub itself, so that the protection holds whatever an agent with the project account's credentials does. Rulesets on a private repository need a paid plan. With the repository private on the free plan, `gh api repos/balvexrider/remote-desktop/rulesets` returned HTTP 403: "Upgrade to GitHub Pro or make this repository public to enable this feature." The owner declined a paid plan, and the code still had to be protected on the server side.

The feasibility study recommends route B for a proprietary commercial product, against route A for a project content to be open source. The security review of step 1.5 (finding M4) pointed out that publishing the source sits uneasily with that reasoning, and asked the owner to confirm the choice in an ADR because it cannot be reversed.

## Decision

Publish the repository on GitHub's free plan, under the project's own account, and protect it with rulesets that nobody can bypass. The owner switches the visibility in the browser after the pre-publication audit of every commit, file and path finds no personal detail.

## Consequences

Risks the owner accepted (security review finding M4):

- Anyone can read and copy the source. Publishing cannot be undone, because copies made while the repository is public stay with whoever made them.
- Modified or rebranded clients are easier to build, for example a client with a weaker consent prompt under a lookalike name. The licence forbids this, but people who build such clients ignore licences.
- Security fixes made in public commits would show a vulnerability before the release that fixes it.

Mitigations:

- The licence notice keeps the code proprietary. The source is published for reference only, and no licence to use, copy, modify or distribute it is granted.
- Security fixes for released versions are prepared in the temporary private fork of a GitHub security advisory, not in public branches (guide section 2.10).
- Rulesets in `.github/rulesets/` protect `main`, `release/*` and all tags, with empty bypass lists (guide section 2.10).

Publishing also opens the repository to text from strangers in issues, comments and pull requests. The guide and the agent instructions file cover that boundary (security review finding M3).

## Alternatives considered

- Paid plan (GitHub Pro) with the repository private. Rulesets would be available and the source would stay private. The owner declined the cost.
- Staying private on the free plan with only client-side protection, meaning the guard hook. The guard is a safety net for agents acting in good faith and has known limits (step 1.4 evidence record). It does not stop a push or merge that it fails to recognise, so the requirement in section 2.10 would not be met.
