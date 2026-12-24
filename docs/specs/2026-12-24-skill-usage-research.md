# Research: using Superpowers, Ponytail and UI UX Pro Max

Date: 24 December 2026. The rules that follow from this research are in section 1.7 of the [development guide](../development-guide.md).

## Versions

| Skill pack | Installed | Latest release | Licence | What the newer version changes for this project |
|---|---|---|---|---|
| [Superpowers](https://github.com/obra/superpowers) | 7.0.2 | 7.1.0, 11 December 2026 | MIT | Small fixes can be approved in one message. A plan run from `main` starts a new branch first. Uncommitted files are listed before a worktree is removed ([release notes](https://github.com/obra/superpowers/blob/main/RELEASE-NOTES.md)) |
| [Ponytail](https://github.com/DietrichGebert/ponytail) | 4.8.4 | 5.4.0, 12 December 2026 | MIT | The review covers bugs, security, load and missing tests as well as excess code. Shortcut comments use `shortcut:` in place of the tool's name ([releases](https://github.com/DietrichGebert/ponytail/releases)) |
| [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | 2.5.0 | 2.15.0, 13 August 2026 | MIT | Adds WinUI and other desktop stacks and corrects outdated Flutter advice ([releases](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/releases)) |

## Superpowers

- The execution skill sends each task to a fresh agent, then reviews it for spec compliance and code quality, and reviews the whole branch once at the end. It says to name the model for every agent, because an agent without one inherits the session's model ([skill](https://github.com/obra/superpowers/blob/main/skills/subagent-driven-development/SKILL.md)).
- The same skill sets a mid-tier model as the lowest for reviewers. It says the cheapest models often take two to three times as many turns on multi-step work.
- The planning skill asks for decisions: signatures, test names and assertions, and exact values. A plan longer than the code it describes has written the code instead ([skill](https://github.com/obra/superpowers/blob/main/skills/writing-plans/SKILL.md)).
- The author reports that giving reviewers a prepared diff file cut token use and time by about 10%, and that merging two reviewers into one cut both by about 15%. The author also says the process is slower and costs more by design ([Superpowers 6](https://blog.fsck.com/2026/06/15/Superpowers-6/)).
- The author found that reviewers given only the diff, without the task brief, still gave confident verdicts on the spec (same post).
- A hook loads the pack's starting instructions at the beginning of every session ([source](https://github.com/obra/superpowers/blob/main/hooks/hooks.json)).
- The optional visual companion loads a logo from the vendor's website, which reveals the installed version. `SUPERPOWERS_DISABLE_TELEMETRY` turns this off ([readme](https://github.com/obra/superpowers/blob/main/README.md#visual-companion-telemetry)).
- On X, [Liran Tal](https://x.com/liran_tal/status/2111986582584754339) likes the pack but calls it "incredibly slow and costly". [Mnimiy](https://x.com/Mnilax/status/2051701429987897712) reports that 20 minutes of brainstorming saved three hours of rework. These are single accounts.

## Ponytail

- The author's benchmark ran 39 tasks five times each with and without the skill. Version 5 wrote 53% less code at 26% lower cost, and passed 87 of 90 hidden checks against 86 without it. Only 18 of the tasks had hidden checks ([results](https://github.com/DietrichGebert/ponytail/blob/main/benchmarks/results/2026-10-07-agentic.md)).
- [LayerLens](https://x.com/layerlens_ai/status/2115077532005617965) tested it on three of its own scripts. With fully specified tickets it passed 60 of 60 tests with 26% fewer lines. With loose tickets it delivered 17 of 22 expected features, against 21 without the skill. The test is small, but it is the only independent one found.
- A hook adds the ruleset to every agent, reviewers included ([source](https://github.com/DietrichGebert/ponytail/blob/main/hooks/ponytail-subagent.js)).
- `/ponytail-task-to-pr`, new in 5.4, publishes reviews and resolves review threads on GitHub ([skill](https://github.com/DietrichGebert/ponytail/blob/main/skills/ponytail-task-to-pr/SKILL.md)).
- Version 5.3 onward keeps a task record under `~/.config/ponytail/band/`. It sends nothing elsewhere unless a webhook address is set ([plugin settings](https://github.com/DietrichGebert/ponytail/blob/main/.claude-plugin/plugin.json)).

## UI UX Pro Max

- The skill recommends generating one design system, saving it as `MASTER.md`, and reading that file for every later screen. Queries should hold one intent in two to five terms, with one retry ([skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/blob/main/.claude/skills/ui-ux-pro-max/SKILL.md)).
- On X, [Mnimiy](https://x.com/Mnilax/status/2051701429987897712) advises skipping it once a design system exists, and using one skill to create and another to audit.
- Local test on version 2.5.0: the query "remote desktop utility tool secure" returned a web landing page layout ("Hero > Features > CTA"), a Google Fonts web import and browser hover rules.
- Local test on version 2.5.0: the Flutter search recommended `MediaQuery.textScaleFactor`, which the Flutter 3.24.5 source marks as deprecated. The [current data](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/blob/main/src/ui-ux-pro-max/data/stacks/flutter.csv) recommends `MediaQuery.textScalerOf`.
- Local test on version 2.5.0: running `--persist` a second time replaced an edited `MASTER.md` without a warning, and there is no `--force` option. Later versions leave an existing file alone unless `--force` is passed.
- The search scripts import no network library.

## Conflicts with this project's rules

| Skill default | Project rule |
|---|---|
| Superpowers saves specs and plans under `docs/superpowers/` | `docs/specs/` and `docs/plans/` (guide section 2.9) |
| Superpowers settles most conflicts itself and stops for four reasons only | Eleven stop rules (section 4.3) |
| Superpowers allows five rounds of fixes, then may carry a finding forward | Work stops after three failed fixes, or while a High finding is open (section 4.3) |
| Superpowers gives the task reviewer the builder's report | Reviewers never receive the builder's summary (section 3.1, stage H) |
| Superpowers offers to merge locally | Only the owner merges (section 2.10). Since version 1.7 of the guide, the lead agent merges too (ADR 0002) |
| Ponytail asks for one small check on new logic | Test first, with coverage thresholds (sections 2.7 and 3.1) |
| Ponytail asks every agent for short replies | Reviews need severity, location, scenario and evidence (appendix A) |
| `/ponytail-task-to-pr` has its own shorter path from task to pull request | Every stage in section 3.1 applies |
| UI UX Pro Max suggests web fonts | Dependencies need a licence check (section 2.5) |

## Limits

Most posts on X about these packs are promotional and repeat the authors' own figures, so they are left out. No source tested the three packs together. X was read without an account, which hides some replies.
