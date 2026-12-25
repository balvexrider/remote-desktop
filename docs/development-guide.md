# Development Guide

Project: remote desktop application (route B, proprietary core)
Version: 1.8, 25 December 2026

Status: version 1.8 is approved when the owner merges the pull request of step 1.6. It changes the order of the checks in section 2.6. The owner approved version 1.7 on 24 December 2026 by merging the pull request that added ADR 0002.
Owner and final approver: the project owner (you)
Companion documents: `docs/feasibility-study.md`, `spikes/stream-spike/README.md`

This guide is the primary roadmap for building the product. It defines how every piece of work is planned, built, tested, reviewed, judged, documented, merged and released, and the order in which it all happens. Nothing is merged, released or deployed unless it has passed the gates described here.

## Contents

0. How to use this guide
1. Roles, agents and skills
2. Engineering standards
3. The standard step workflow
4. Quality gates, severity rules and stop rules
5. Phase 1: Repository and engineering infrastructure
6. Phase 2: Architecture, security design and technical spikes
7. Phase 3: Core engine
8. Phase 4: Backend services and staging infrastructure
9. Phase 5: Host agents for macOS and Windows
10. Phase 6: Controller apps and user interface
11. Phase 7: System integration and hardening
12. Phase 8: Security validation and compliance
13. Phase 9: Production infrastructure and release engineering
14. Phase 10: Beta and public launch
15. Phase 11: Operations and later roadmap
16. Bringing in human contributors
17. Appendices: templates, rubric, checklists

---

## 0. How to use this guide

### 0.1 Structure

The work is divided into eleven phases. Each phase has numbered steps (for example step 3.4). Every step is carried out with the standard step workflow in section 3, which fixes the order of planning, building, testing, documenting, reviewing, judging and merging. Section 3.1 is for steps that change code or configuration. Section 3.2 is for steps that produce documents or carry out activities (research, specifications, spikes, legal work, external tests, drills, beta and launch). Phases 1 to 10 each end with a gate (G1 to G10). The next phase cannot start until its gate is passed and recorded. Phase 11 is continuous: every release in it passes the release gate (section 4.5).

Each phase section lists what is specific to that phase. Everything in sections 2, 3 and 4 applies to every step in every phase. Where a phase section says "standard" for an element, the global rule for that element applies unchanged.

| Guide phases | Matches study roadmap |
|---|---|
| 1 and 2 | Study Phase 0 (decisions and spikes) |
| 3 to 10 | Study Phase 1 (MVP) |
| 11 | Study Phases 2 and 3 |

### 0.2 Decisions already made

These come from the feasibility study and its follow-up and are not reopened without an ADR (architecture decision record) approved by the owner.

- Route B: proprietary code, built on permissively licensed libraries. No RustDesk code.
- Rust core, Flutter user interface, WebRTC transport, H.264 first.
- First market: consumers and small users. The connect flow must be as simple as possible, with a free tier.
- MVP hosts: Windows and macOS. MVP controllers: Windows, macOS, Android, iOS. Android host waits for the later roadmap.
- GitHub hosts the repository.
- Team model: the owner plus Claude agents now, human contractors later (section 16).

### 0.3 Principles

1. Security is a design input, not a final check. Every step that touches network input, authentication, cryptography, privileges, files or dependencies gets a security review before merge.
2. Evidence over claims. A step is done when its evidence (test output, benchmark results, review reports, judge verdict) is attached to the pull request, not when an agent says it is done.
3. Independent review. The agent that built something never reviews it. Reviewers receive the code and the specification, never the builder's summary of what it did.
4. Smallest change that works. Every addition passes the simplicity ladder in section 2.4 before code is written.
5. One recorded decision per gate. The lead agent decides routine gates on the evidence of independent reviewers and the judge. The owner decides what section 0.5 lists.
6. Stop early. When a gate fails, work on that step stops until the cause is found and fixed (section 4.3).

### 0.4 Changing this guide

The guide is versioned in the repository. Changes go through a pull request with a short rationale, are reviewed by `development-judge` for consistency with the rest of the guide, and are merged by the owner. Changes that weaken a gate also need an ADR approved by the owner. If it is unclear whether a change weakens a gate, it counts as one that does.

### 0.5 What the owner decides

The lead agent plans, designs, builds, reviews, merges and signs phase gates G1 to G9 without waiting for the owner ([ADR 0002](adr/0002-agent-merges.md)). These stay with the owner:

- public releases: tags, merges into `release/*` branches, merges of fixes for released versions, release records, production deployments, store submissions, rollouts, the beta plan, and the launch decision with gate G10
- any change that weakens a gate, a check, a stop rule, a budget or a protection, and every pull request that changes a file ADR 0002 locks, such as this guide, an ADR, the guard, the rulesets, the workflows or the agent definitions
- reopening a decision in section 0.2, and whether the repository stays public (ADR 0001)
- resuming work after a stop, except where section 4.3 says otherwise, and accepting a known security risk, which includes leaving a security finding open
- money, contracts, legal matters and code from outside contributors
- passwords, tokens, signing credentials, account and repository settings
- updates to installed skills, and changes to agent definitions outside the repository, such as `development-judge`, because the merges rest on it and both affect the owner's other projects.

The lead agent sends the owner a short summary after each merge and at each phase gate, and tells them at once about a Critical finding or a stop that waits for them. The owner can take back any decision at any time.

---

## 1. Roles, agents and skills

### 1.1 Human roles

| Role | Who | Responsibilities |
|---|---|---|
| Owner | You | Decides what section 0.5 lists. Accepts or rejects risk. Runs user-triggered commands (`/ship`, `/steward`, `/code-review ultra`). Holds production and signing credentials. |
| Contractors (later) | Engineers you hire | Own a code area (section 16). Review pull requests in their area. Never approve their own work. |
| External specialists | Penetration testers, a lawyer | Independent security test before launch. Codec licensing, privacy and terms advice. |

### 1.2 The lead agent

The main Claude Code session acts as the lead agent (orchestrator). It:

- reads the guide and the current step, checks prerequisites and gates
- invokes process skills in the order section 3 sets
- dispatches builder agents for implementation and reviewer agents for reviews
- collects evidence and review reports into the pull request
- approves designs and plans, signs phase gates G1 to G9 and merges, within section 0.5
- sends the owner a short summary after each merge and at each phase gate.

The lead agent never reviews its own work, never merges without a judge PASS, and never weakens a gate.

### 1.3 Existing agents

| Agent | Type | Used for |
|---|---|---|
| `development-judge` | Judge, read-only | Scored, evidence-based verdict on each step and each phase gate. Also reviews agent and skill definitions. |
| `devops-engineer` | Builder | Servers, CI/CD, Docker, DNS, TLS, secrets, backups, monitoring. |
| `macos-swift-engineer` | Builder | Native macOS code in Swift: capture, encoding, input, daemons, Keychain, permissions. |
| `Plan` | Planner, read-only | Drafts implementation plans and trade-offs for the lead agent. |
| `Explore` | Search, read-only | Finds code and patterns across the repository. |
| `general-purpose` | Builder | Fallback for tasks no specialised agent covers. |
| `voltagent-biz:technical-writer` | Writer | User guides, API references, runbooks. |
| `voltagent-biz:license-engineer` | Reviewer | Dependency licence compliance and third-party notices. |
| `voltagent-biz:legal-advisor` | Advisor | Terms, privacy policy drafts, legal risk notes. Never a substitute for a lawyer. |
| `voltagent-biz:product-manager` | Advisor | Scope and priority decisions at phase boundaries. |
| `voltagent-biz:project-manager` | Tracker | Keeps the roadmap, issues and gate records up to date. |
| `voltagent-biz:ux-researcher` | Advisor | User research plans and beta feedback analysis. |
| `voltagent-biz:content-quality-editor` | Editor | Final pass on store listings, website and in-app text. |

### 1.4 Project agents to create in Phase 1

These roles have no existing agent. They are created in step 1.3 as files in `.claude/agents/` using the template in appendix A. Reviewer agents have no Write or Edit tools. They keep Bash so they can run tests and benchmarks, so they always work in a disposable worktree that is checked for changes after each review (section 3.1, stage H). Where a reviewer produces content for the repository (threat model text, a performance baseline, a report), it returns that content and the lead agent or a builder commits it.

| Agent | Type | Responsibilities |
|---|---|---|
| `rust-core-engineer` | Builder | Rust core crates: protocol, crypto, session, transport, media pipeline, input, file transfer, FFI. Test-first. |
| `windows-host-engineer` | Builder | Windows service, session helper, DXGI capture, Media Foundation and vendor encoders, `SendInput`, `SendSAS`, secure desktop, DPAPI and TPM key storage, installer. |
| `flutter-ui-engineer` | Builder | Flutter apps for all four platforms, `flutter_rust_bridge` bindings, remote view rendering, state management. |
| `android-engineer` | Builder | Android-specific code (controller first, host later). Loads the `android-senior` skill. |
| `ios-engineer` | Builder | iOS-specific code (controller first, broadcast extension later). Loads the `apple-design` skill for UI. |
| `backend-engineer` | Builder | Rendezvous and API service, database schema and migrations, signalling, TURN credential issuing. |
| `qa-engineer` | Builder (tests only) | End-to-end tests, network emulation scenarios, soak and chaos tests, test matrices. Does not change product code. |
| `security-auditor` | Reviewer, read-only | Threat model upkeep, security review of every security-relevant change, `unsafe` code review, privilege boundaries, dependency risk. |
| `crypto-reviewer` | Reviewer, read-only | Protocol and cryptography design and code: identity keys, PAKE, fingerprint binding, session resumption, key storage. Reviews designs before code is written. |
| `architecture-reviewer` | Reviewer, read-only | Checks changes against ADRs, module boundaries, dependency direction and the public API surface. |
| `performance-analyst` | Reviewer, runs benchmarks | Runs the benchmark and network emulation suites, compares results with the baseline, reports regressions. Cannot edit source. |

### 1.5 Skills catalogue

Section 1.7 says how the Superpowers, Ponytail and UI UX Pro Max skills are used and which rule wins when a skill and this guide differ.

Process skills (how work is done):

| Skill | When it is invoked |
|---|---|
| `superpowers:brainstorming` | Before designing any new feature, component or user flow whose behaviour is not fully specified. |
| `mattpocock-skills:codebase-design` | When defining module boundaries, crate layout or interfaces. |
| `mattpocock-skills:domain-modeling` | When modelling accounts, devices, pairings, permissions and sessions. |
| `mattpocock-skills:grilling` | To stress-test every ADR, every protocol or cryptography design, and any plan the owner marks high risk, before approval. |
| `mattpocock-skills:research` | To gather primary-source facts (platform APIs, policies, standards) into a repository document. |
| `mattpocock-skills:prototype` | For throwaway prototypes and spikes. |
| `superpowers:writing-plans` | After a design is approved, to write the step plan. |
| `superpowers:using-git-worktrees` | At the start of every step, to isolate its branch, and to give reviewers a disposable checkout. |
| `superpowers:test-driven-development` | For all product code: failing test first. |
| `superpowers:subagent-driven-development` | To execute a plan by dispatching builder agents task by task. |
| `superpowers:executing-plans` | When the lead agent implements a small plan itself. |
| `superpowers:dispatching-parallel-agents` | To run independent reviews or independent tasks at the same time. |
| `superpowers:systematic-debugging` | For every bug, failing test or unexpected behaviour, before any fix. |
| `superpowers:verification-before-completion` | Before any claim that a task or step is complete. |
| `superpowers:requesting-code-review` | At the end of implementation, to start the review stage. |
| `superpowers:receiving-code-review` | When acting on review findings. |
| `superpowers:finishing-a-development-branch` | To integrate a finished, reviewed branch. |

Review and quality skills:

| Skill | When it is invoked |
|---|---|
| `code-review` | Correctness review of every pull request. Level `high` by default, `xhigh` for security-relevant changes, `max` for cryptography, authentication and privilege code. |
| `security-review` | Every pull request that touches a security-relevant area (section 3.1, stage H). |
| `simplify` | Every pull request, for reuse and simplification. It normally applies its fixes, so it runs in the review worktree where writes are blocked, and its suggestions are reported for the builder to apply. |
| `ponytail:ponytail-review` | Every pull request, for over-engineering (section 1.7). |
| `improve` | Read-only audit of the whole codebase at the end of each phase. |
| `mentor` | Second opinion on high-risk decisions (protocol, privilege model, release strategy). |
| `devops-pro` | Standard for all infrastructure, CI and deployment work. |
| `devops-guide` | Interactive walkthroughs when the owner performs infrastructure steps by hand. |
| `android-senior` | All Android code and its reviews. |
| `apple-design` | All macOS and iOS interface work and its reviews. |
| `mobile-uiux-senior` | Mobile flows, navigation and platform conventions. |
| `ui-ux-pro-max:ui-ux-pro-max` | Choosing the visual direction in step 2.8, then platform searches while building screens (section 1.7). |
| `ux-critic` | Scored critique of every user-facing screen before its step is approved. |
| `senior-frontend` | Any web interface (account console, website). |
| `humanizer` | All text read outside the chat: documentation for others, store listings, website, in-app text, legal drafts. |
| `legal-risk-assessment` | Classifying legal risks before release. |
| `update-config` | Creating Claude Code hooks and permissions in step 1.4. |
| `understand-anything:understand-onboard` | Onboarding contractors (section 16). |
| `schedule` | Recurring background audits in Phase 11. |

User-triggered commands (agents may recommend them, only the owner runs them):

| Command | When |
|---|---|
| `/ship` | To commit, push and open the pull request for a finished step, then watch CI. |
| `/steward` | To watch an open pull request through CI and review comments until it is merged or closed. |
| `/code-review ultra` | Deep multi-agent cloud review. Required at the end of Phases 3, 5, 7 and 8, and at every release gate. |

### 1.6 Assignment matrix

R = does the work, A = approves, C = consulted (reviews), I = informed.

| Activity | Lead agent | Builders | Reviewers | Judge | Owner |
|---|---|---|---|---|---|
| Design and ADRs | A, R | C | C | C | I (A for section 0.5) |
| Step plan | A, R | C | C | | I |
| Implementation and tests | I | R | | | I |
| Static checks and CI | R | R | | | I |
| Code, security, architecture, performance reviews | R (dispatch) | | R | | I |
| Judge verdict | R (dispatch) | | | R | I |
| Merge | A, R | | | C | I (A, R for section 0.5) |
| Phase gate | A, R | | C | R | I (A for G10) |
| Release | R (prepare) | | C | C | A, R |

### 1.7 Using the skills together

Superpowers sets the order of work, Ponytail limits how much is built, and UI UX Pro Max helps choose a visual direction. The evidence behind these rules is in `docs/specs/2026-12-24-skill-usage-research.md`.

When instructions differ, follow them in this order: the owner, `CLAUDE.md`, this guide, the agent's own definition, then the skill. A skill never removes a stage, a review, a test or an approval.

| Stage (section 3.1) | Superpowers | Ponytail | UI UX Pro Max (steps with screens) |
|---|---|---|---|
| B Design | `superpowers:brainstorming` | Ask whether each part needs to exist | One design system search, only while no approved design system exists |
| C Plan | `superpowers:writing-plans` | Record the simplicity ladder answer | List the design system rules the screen uses |
| E Build | `superpowers:subagent-driven-development` or `superpowers:executing-plans`, with `superpowers:test-driven-development` | Level `full` | Platform searches for the screen being built |
| H Review | `superpowers:requesting-code-review` | `ponytail:ponytail-review` | Not used. `ux-critic` reviews screens, so the skill that suggested a design does not judge it |
| K Merge | `superpowers:finishing-a-development-branch` | | |

The other stages use the skills section 3.1 names for them.

Superpowers:

- Save designs in `docs/specs/` and plans in `docs/plans/`, not in the skill's own folders.
- A small change may have a short plan, and a short design when it needs one. The lead agent still approves them before the build starts.
- A plan records decisions: files, signatures, test names with their assertions, exact values and acceptance criteria. Leave function bodies out unless the algorithm itself is the decision.
- Use `superpowers:subagent-driven-development` when a plan has several independent tasks, or touches cryptography, authentication, privileges or untrusted input. For other small or tightly linked work, use `superpowers:executing-plans`.
- Run one builder at a time in a worktree. Give each builder its task brief as a file, with every requirement written down.
- Name the model for every agent. Clear, mechanical tasks can use a small model. Reviewers use a mid-tier model or better. Design work, `security-auditor`, `crypto-reviewer`, `development-judge`, the `security-review` skill and `code-review` at `xhigh` or `max` use the most capable model available.
- The skill settles most open questions itself and carries on. Here it may do that only for choices inside the approved plan, and it records each one in the pull request. Every stop rule in section 4.3 still stops the work.
- The skill checks each task during stage E and gives that reviewer the builder's report. Here the reviewer gets the task brief, the diff, and the test commands with their output, and never the report. It works in a review worktree like any other reviewer.
- The task check never counts as a stage H review. R1 takes the place of the skill's final whole-branch review.
- Treat the skill's Important findings as High, and fix every High finding before starting the next task. Stop after three failed fixes, where the skill allows five. Only Medium and Low findings may stay open at the end of stage E, and they go into the pull request and the stage H findings list. For an unfixed security weakness, the pull request and the list carry only a neutral reference, and the detail is tracked privately (section 2.10).
- When finishing a branch, choose the pull request or keep the branch. Never choose the local merge. Never delete uncommitted files without the owner's answer about those files.
- The optional visual companion loads a logo from the vendor's website, which reveals the version in use. Set `SUPERPOWERS_DISABLE_TELEMETRY=1` before using it.

Ponytail:

- Builders work at level `full`. Level `ultra` is not used, because it reopens decisions that are already approved.
- The ruleset reaches every agent through a hook. Its rules on short replies do not apply to reviewers or the judge, who report every finding in the format their definition sets.
- Its "one small test" is a minimum. Test-first work and the coverage thresholds in section 2.7 still apply.
- Builders list anything they skipped. If the approved plan asked for it, the task is not finished.
- Mark a deliberate shortcut with `shortcut: <the limit>, <when to upgrade>`. Never use the skill's name in the marker. Each phase gate lists the markers with `git grep -n 'shortcut:' -- ':!docs'` and opens an issue for each one whose limit has been reached. A shortcut that leaves a security weakness is not marked this way. It is tracked privately (section 2.10).
- `ponytail:ponytail-review` never replaces R1 or the security review. Version 4 looks only for excess code. Version 5 also reports bugs, risks and missing tests, and those findings get a severity from section 4.1 like any other.
- `/ponytail-task-to-pr` is not used. It publishes reviews on GitHub and skips this guide's design, plan approval and judge stages.

UI UX Pro Max:

- In step 2.8 the lead agent generates one design system with `--design-system --persist -p remote-desktop --output-dir <path>`, where the path is the full path of the `docs` folder in its worktree. The result is a draft. The lead agent removes web-only advice such as landing page sections, hover rules and web font imports, and the rest is approved with the design.
- After approval, `docs/design-system/remote-desktop/MASTER.md` is the source for colour, type and spacing. Builders read it before each screen, and a file in `pages/` may override it for one screen. After approval, never run `--persist` again unless the owner asks, because version 2.5.0 overwrites `MASTER.md` without warning. Write page files by hand.
- Native conventions win over its suggestions: `apple-design` on macOS and iOS, `android-senior` on Android, and `mobile-uiux-senior` for mobile flows.
- Search for one thing at a time in two to five words, and name the `--domain` or `--stack`. Retry once. If nothing fits, say so and do not present general advice as a match.
- Check any API it names against the platform's current documentation.
- Use system fonts by default. Any other font is a dependency under section 2.5, is bundled with the app, and is never downloaded while the app runs.

Adding or updating a skill:

1. Skills are third-party instructions that agents obey, so check them as carefully as a dependency. Read the skill text, hooks and scripts. Record the source, version, licence, what runs automatically and what is sent over the network.
2. Compare it with the skills in section 1.5. Add it only if it covers something they do not, and state which skill gives way where they overlap.
3. Compare its defaults with sections 2 to 4 and write down each conflict and the rule that wins.
4. Update between steps, never during one, after reading the release notes. The owner approves updates, because installed skills affect their other projects.
5. Record the result in `docs/specs/` and change this section through section 0.4.

---

## 2. Engineering standards

### 2.1 Repository layout

One repository (monorepo), so protocol, core and apps change together and stay compatible.

```
remote-desktop/
  core/            Rust crates, members of the root workspace: proto, crypto, session, transport, media, input, transfer, ffi
  host/macos/      Swift host pieces (capture, encoder, daemon, permissions)
  host/windows/    Windows service, session helper, installer
  apps/flutter/    Controller and host user interface for all platforms
  server/          Rendezvous and API service, migrations
  infra/           Deployment configuration (staging, production), TURN configuration
  tools/           Network emulator, benchmark harness, test utilities
  spikes/          Throwaway spikes, never built into products
  docs/            adr/, specs/, plans/, threat-model/, runbooks/, gates/, guides
  .claude/         agents/, settings.json (hooks)
  .github/         workflows/, pull request and issue templates, CODEOWNERS, rulesets/
```

Directories are created when the first step that needs them starts, not in advance.

### 2.2 Toolchains

- Versions are pinned in the repository: `rust-toolchain.toml` (stable), a dated nightly Rust toolchain used only for fuzzing and Miri (recorded in `docs/toolchains.md` and used through `just fuzz` and `just miri`), Flutter version file, Xcode version noted in `docs/toolchains.md`, Android Gradle and SDK versions in the build files.
- One command runs every local check: `just check` (section 2.6). CI runs the same command, so local and CI results match.

### 2.3 Language standards

| Language | Format | Lint and static analysis | Rules |
|---|---|---|---|
| Rust | `rustfmt` | `clippy` with warnings as errors, `cargo-deny`, `cargo-audit`, `cargo-machete`, `cargo-geiger` report | `#![forbid(unsafe_code)]` in every crate except the FFI and platform crates. Each `unsafe` block carries a `// SAFETY:` comment and is reviewed by `security-auditor`. No `unwrap` or `panic` on data from the network or disk. Errors are typed. |
| Swift | `swift-format` | SwiftLint, Xcode static analyser | No force unwraps on external data. Keychain access only through one wrapper. |
| Kotlin | ktlint | detekt, Android Lint | As per the `android-senior` skill. |
| Dart | `dart format` | `flutter analyze` with strict lints | No business logic in widgets. State flows one way. |
| C and C++ (only if a vendor SDK forces it) | `clang-format` | `clang-tidy` | Kept in a thin wrapper with a Rust or Swift interface. |
| Shell and CI files | `shfmt` | `shellcheck`, `actionlint` | |

Semgrep runs on the whole repository in CI with security rule sets. CodeQL runs for the languages it supports.

### 2.4 Simplicity ladder

Before writing any new code or adding any dependency, the builder stops at the first rung that holds and notes it in the plan:

1. Does this need to exist at all?
2. Does the repository already have it?
3. Does the standard library do it?
4. Does the operating system or platform provide it?
5. Does an existing dependency do it?
6. Can it be a few lines?
7. Only then, the minimum new code.

Deliberate shortcuts with a known limit carry a comment in the form `shortcut: <the limit>, <when to upgrade>`. `ponytail:ponytail-review` and `simplify` check this on every pull request.

### 2.5 Dependency and licence policy

- Allowed licences: MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, ISC, Zlib, Unicode, CC0, and the AOMedia patent licence. MPL-2.0 only with `voltagent-biz:license-engineer` approval.
- Banned: GPL, AGPL, LGPL, SSPL and any licence that would force the product's source open. No code copied from RustDesk or any other copyleft project.
- A tool that only runs on development machines or in CI, such as ShellCheck, may have a banned licence. It is never linked, copied from, bundled or shipped, and none of its own code may end up in what it generates for the product. It still needs a pinned version, a maintenance check and a note in the pull request. Rust dev-dependencies are not tools in this sense, so the normal licence rules apply to them.
- `cargo-deny` enforces this for Rust. Equivalent licence checks run for Dart, Kotlin and Swift packages.
- Every new dependency needs: the simplicity ladder answer, licence check, maintenance check (recent releases, open security issues), and a note in the pull request. New native dependencies also need `security-auditor` review.
- Advisories are checked on every CI run and daily on `main`.

### 2.6 The local check command

`just check` runs, in this order, and stops at the first failure:

1. Formatting check for all languages.
2. Licence and advisory checks. They come before anything is built, because a lint or a test already runs the build scripts and macros of a dependency.
3. Secret scan (`gitleaks`).
4. Lints and static analysis.
5. Unit and property tests.
6. Integration tests that need no external services.
7. Coverage report with thresholds (section 2.7).

Pre-commit hooks (installed in step 1.6) run steps 1, 3 and 4. The secret scan reads the staged changes. Format and lint read the whole workspace and the spikes, and are skipped when no code is staged. Because the command stops at the first failure, a separate `just check-all` runs every check and reports all failures together, which CI uses so one run shows every problem.

### 2.7 Testing standards

| Level | What | Tools | Where it runs |
|---|---|---|---|
| Unit | Functions and state machines | `cargo test`, `flutter test`, XCTest, JUnit | Every commit, CI |
| Property | Parsers, codecs wrappers, state machines | `proptest` | Every commit, CI |
| Fuzzing | Every parser of untrusted input: protocol messages, signalling messages, SDP handling, file transfer paths and names, clipboard data | `cargo-fuzz` | CI smoke run on each pull request (short), nightly long runs |
| Mutation | Cryptography, authentication, permission checks | `cargo-mutants` | Weekly and at phase gates |
| Integration | Two peers in one process, core with emulated links, server with a real PostgreSQL | Rust test harness, `tools/netem`, testcontainers | CI |
| Network emulation | All link profiles from the study and spike | `tools/netem` | CI (short), nightly (full) |
| End-to-end | Real apps on real or virtual machines | Scripted test plans run by `qa-engineer` | Self-hosted runners, phase gates |
| Compatibility | Current build against the previous release (protocol N-1) | E2E harness | Every release |
| Soak | Long sessions, memory and handle leaks | E2E harness | Phase 7 onward, before every release |

Coverage thresholds (line coverage):

| Area | Minimum |
|---|---|
| `core/crypto`, `core/proto`, `core/session`, server authentication and permissions | 90%, plus fuzzing and mutation testing |
| Other Rust crates and the server | 80% |
| Flutter, Swift and Kotlin code | 60%, with UI flows covered by end-to-end tests |

A pull request may not lower coverage of a package below its threshold.

Tests must be deterministic. A flaky test is either fixed in the same pull request or quarantined with an issue, an owner and a fix date. No more than three quarantined tests may exist at any time. Above that, feature work stops until the number is back under the limit.

### 2.8 Performance budgets

Initial budgets come from the feasibility study and spike 1. They are revised by ADR after Phase 2 spikes give better data.

| Metric | Budget |
|---|---|
| Capture to decoded frame, LAN, 1080p | Median at most 25 ms with hardware encoding |
| Capture to decoded frame, 1 Mbit/s profile | Median at most 100 ms, 95th percentile at most 300 ms |
| 256 kbit/s profile | Session usable within 2 seconds of connecting, no keyframe request loops, no freezes over 2 seconds in a 5 minute run |
| Static screen bandwidth | At most 10 kbit/s of video |
| Host CPU on a static screen | At most 2% of one core |
| Host memory | At most 150 MB resident |
| Time from "connect" to first frame (direct path) | At most 2 seconds on broadband |
| iOS broadcast extension memory (later) | Under 40 MB, leaving margin below the 50 MB limit |

A change that makes a budgeted metric more than 10% worse than the stored baseline fails the performance gate unless an ADR accepts it.

### 2.9 Documentation standards

| Document | Location | When |
|---|---|---|
| ADR | `docs/adr/NNNN-title.md` | Every architectural decision or change to a decision |
| Design spec | `docs/specs/YYYY-MM-DD-topic.md` | Every feature or component designed through brainstorming |
| Design system | `docs/design-system/remote-desktop/` | Created in step 2.8, updated when an approved design changes it |
| Step plan | `docs/plans/YYYY-MM-DD-step-N.M-topic.md` | Every step |
| Threat model | `docs/threat-model/` | Created in Phase 2, updated whenever a trust boundary changes |
| Gate record | `docs/gates/GN.md` | Every phase gate |
| Release record | `docs/gates/release-vX.Y.Z.md` | Every release (section 4.5) |
| Evidence record | `docs/evidence/` | Evidence from activities outside the repository (section 3.2) |
| Runbook | `docs/runbooks/` | Every operational procedure |
| Code documentation | In the code | Every public Rust item, every FFI function, every security assumption |
| Changelog | `CHANGELOG.md` | Every user-visible change |

Text read by people outside the team (user guides, store text, website, legal drafts) goes through the `humanizer` skill and uses British English.

### 2.10 Git workflow

Hosting and protection:

- Public GitHub repository on GitHub's free plan, under the project's own account. A public repository makes rulesets available without a paid plan. ADR 0001 records the decision and the risks the owner accepted.
- The rulesets are stored in `.github/rulesets/`, and the live rulesets match those files. Their bypass lists are empty, so no push or pull request merge can bypass them, the owner's included. Two exceptions remain. The owner can edit or turn off a ruleset as admin in the browser, and the procedures in this section rely on that. GitHub also documents that merging from a security advisory does not enforce the branch protection rules (see "Versions and releases").
- Changing a ruleset: the file changes first, through a pull request. After the merge the owner edits the live ruleset in the browser to match, and the lead agent runs the ruleset check below. A ruleset that was deleted is restored by importing its file. Never import a file over a live ruleset, because GitHub would create a second one.
- Ruleset check: `gh api repos/balvexrider/remote-desktop/rulesets` lists the rulesets, and adding `/<id>` shows one. Both must read `active`, have an empty `bypass_actors` list, and match the files on `main` in target, conditions and rules. The agents' token received the bypass field when this was tested on 24 December 2026, but GitHub documents the field only for users who can edit the ruleset. If it is missing from the answer, the bypass list is not verified and the owner checks it in the browser. The lead agent runs the check before every merge, at every phase gate and after every ruleset switch.
- Ruleset switch: when a procedure needs a ruleset off, the owner turns off only that ruleset in the browser, makes the one change, and turns it straight back on. The lead agent then runs the ruleset check, and compares `git ls-remote --heads --tags origin` from before and after to confirm that only the intended branch or tag changed. Agents never turn a ruleset off or on.
- `main` and `release/*` branches are in the branch ruleset: pull request required, squash as the only merge method, linear history, signed commits, no new `release/*` branches, no force pushes, no deletions. Required status checks are added to the ruleset in step 1.7, when CI exists.
- All tags are in the tag ruleset, which blocks creating, moving and deleting them. Only the owner creates tags, using the release procedure under "Versions and releases".
- While the owner is the only human, required approving reviews is set to 0, because GitHub does not let the author of a pull request approve it and every pull request is opened under the owner's account. The judge's PASS on the head commit takes the place of that approval. `.github/CODEOWNERS` names the owner for everything, and code owner review stays off while required approvals are 0. When a second maintainer joins (section 16), required approvals goes to 1 with CODEOWNERS review.
- The agents' `gh` login uses a fine-grained token for this repository only, with Contents, Pull requests and Issues read and write, and Actions, Commit statuses and Metadata read. It has nothing else, and it expires on 12 March 2027. The lead agent needs Contents write to merge. The token cannot change settings, rulesets or visibility, and the rulesets refuse direct pushes to `main` and new tags whatever the token allows. GitHub may accept release changes, branch renames and push protection bypasses from it, so the guard hook refuses everything through `gh` that is not on its short list (ADR 0002). Auto-merge stays off. The owner keeps admin access in the browser.
- Token renewal: before the token expires, the owner creates a new one in the browser with the same repository, permissions and a new expiry date, pastes it into `gh auth login --with-token` in their own terminal, and deletes the old one. The owner never uses the browser login of `gh` on the agents' machine, because it stores a full-access credential that agents could use. The lead agent then checks that `GH_TOKEN` and `GITHUB_TOKEN` are not set, that `gh auth status --active` shows the project account with a `github_pat_` token kept in the keyring and not in a file, that the token cannot read any other repository of the account, that the expiry header is the new date, that reading the repository's Actions permissions and webhooks is refused with a 403, and that a merge still works at the next pull request. Then it updates the date here.
- Known limit: agents can also use the browser through the browser extension, where the owner is signed in as admin, and the token does not limit what is done there. Agents use the browser only when the owner asks for it in chat, and never open repository settings pages.
- While the project has no outside contributors, GitHub's interaction limits restrict issues, comments and pull requests to repository collaborators. A limit lasts at most six months, so the owner renews it every six months.
- The project accepts no code from outside. Pull requests from other accounts are closed without merging. Security reports are welcome through private vulnerability reporting. Accepting outside code needs the owner's decision and a written rights agreement first (section 16).
- Security findings that are not yet fixed never go into a public issue, pull request, document or commit. They are tracked in a draft GitHub security advisory, which the owner creates. Public records give only a neutral reference until the fix is released. This covers any weakness still open when a step merges, and at any time a weakness in a released version, a live service or the project's accounts. It does not cover findings fixed in the same pull request, or known limits that the owner has accepted and agreed to publish.
- Removing a secret from history (stop rule 5, section 4.3) needs a force push, which the rulesets block. After the secret is rotated, the owner uses the ruleset switch for the branch ruleset, and also for the tag ruleset if a tag contains the secret, and cleans every affected branch and tag. A force push cannot change the copies GitHub keeps for pull requests (`refs/pull/*`), so the owner also asks GitHub Support to remove those. Support may decline when the secret no longer works. The answer and any copies that remain are then recorded as accepted.

Branches and worktrees:

- One branch per step, created with `superpowers:using-git-worktrees`: `feat/<step>-<slug>`, `fix/<slug>`, `chore/<slug>`, `docs/<slug>`, `spike/<slug>`.
- Branches live for days, not weeks. A step too big for one branch is split in its plan.
- Spike branches never merge product code. Spike results merge only as documents and code under `spikes/`.

Commits:

- Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`, `chore:`, `perf:`, `security:`).
- Each commit builds and passes `just check`. The body says why, not what.
- Commits carry no AI attribution and no `Co-authored-by` line for an AI (CLAUDE.md, "Identity and privacy").
- No secrets, keys, certificates, `.env` files or local settings files are ever committed.

Pull requests and merging:

- Every step opens a draft pull request at stage D using the template in appendix C. Evidence collects in it as the step proceeds. Every required field is filled before stage H (review) starts.
- Merge method: squash merge, with the pull request title and description as the commit message.
- The lead agent merges, and helper agents never do. The owner merges what section 0.5 reserves. `/ship` and `/steward` are instructed never to merge.
- Before merging, the lead agent checks that the judge returned PASS for the head commit and that the report is on the pull request, that no Critical or High finding is open, that every check is green, that the ruleset check passes, and that the title and description are ready to become the commit message. The first line under `## Judge verdict` is `PASS at` and the commit hash, with nothing after it but the score, for example `PASS at 1234567, 84/100.` It then runs the command in ADR 0002, and the guard hook checks the conditions listed there. If the report describes a security weakness that is still open, the public copy carries only a neutral reference (section 2.10).
- For a merge that stays with the owner, the lead agent sends a summary and the same command. The owner runs it in their own prompt, or merges in the browser after checking that the head is the judged commit. The owner never signs in to `gh` with the browser login on the agents' machine.
- The lead session starts in the main checkout. Merges run from there, brought up to date, because a session opened in a step worktree runs that worktree's guard. Agents never start other sessions. The owner starts scheduled runs, and those never merge.
- If the merge command fails, the lead agent first reads the state of the pull request and its merge commit. GitHub may have merged although the command reported an error.
- After every merge, the lead agent checks the new commit on `main`: author, committer, GitHub's signature, the message, and that it changes the same files as the pull request. Until CI exists, it also runs the guard's self-checks and the tests of the workspace on `main`. A fresh subagent compares the judge's report on the pull request with what the judge returned in the session. The lead agent records the results in the pull request, deletes the branch and worktree, confirms that CI on `main` is green once it exists, and ticks the step in the roadmap issue.
- If the lead agent's own latest merge broke `main`, it may undo that merge without waiting for the owner. Broken means that a CI check, the guard's self-checks or the tests of the workspace fail on `main`, and that the failure repeats or has a cause in the merged change. One failure of a build machine is not enough. The undo is a pull request that is the exact reverse of the merge. A fresh reviewer confirms that it is exact, and the judge returns PASS. The lead agent tells the owner at once and waits for them before it tries the change again. If the merge changed a locked file, the owner merges the undo. An undo that would bring back a security weakness also waits for the owner. Every other repair of a broken `main` waits for the owner (stop rule 1). A wrong change that did not break `main` is undone with a normal pull request.
- Review threads are resolved by the lead agent only after the reviewer who opened them has confirmed the fix. The owner resolves their own threads.

Versions and releases:

- Semantic versioning for apps and the server. The protocol has its own version number, negotiated at session start.
- Releases are tagged on `main` (`vX.Y.Z`). Hotfixes use a `release/X.Y` branch cut from the tag. The lead agent then opens an ordinary pull request that brings the fix to `main`, and the owner merges it (section 0.5).
- Release procedure for tags: the owner creates the tag with the ruleset switch on the tag ruleset. The ruleset covers all tags, so every tag is created this way.
- Hotfix branch procedure: the owner creates `release/X.Y` from the release tag with the ruleset switch on the branch ruleset.
- Security fixes for released versions are prepared and reviewed in the temporary private fork of a GitHub security advisory, so the fix does not show the vulnerability early:
  1. CI does not run in the private fork, so the builder runs `just check-all` on every supported platform, and the owner attaches the output to the advisory, because the agents' token cannot. Reviews and the judge run on the fork's head commit. Before work starts, the owner checks who has access to the advisory.
  2. Items 2, 4 and 6 of the release gate (section 4.5) pass on the judged commit while it is still private. The owner then has the judged commit pushed to a public `fix/` branch and opens an ordinary pull request. The description and the commit messages do not explain the vulnerability. The judge confirms that the content is the same as the judged fork.
  3. The owner merges when CI is green. The rest of the release gate follows at once, with no item skipped, and the release goes out as soon as it passes. The advisory is published after the release.
  4. Nobody uses the merge button in the advisory, because it skips the branch protection rules and CI.

### 2.11 Definitions of Ready and Done

A step is Ready when:

- its prerequisites and the previous gate are passed
- its design is approved (or it needs none, which the plan states)
- its plan is approved (stage C)
- the test approach and acceptance criteria are written in the plan.

A step is Done when:

- every acceptance criterion in its plan is met with attached evidence
- `just check` and CI are green
- all mandatory reviews have no open Critical or High findings
- the judge verdict on the head commit is PASS
- documentation is updated
- the pull request is merged.

---

## 3. The standard step workflow

### 3.1 Steps that change code or configuration

Every such step runs these stages in this order. A stage cannot start until the stage before it has finished. From stage D onward the lead agent records each stage's output in the step's draft pull request.

#### Stage A: Prepare

1. Read the step in this guide and its prerequisites. Confirm the previous gate record exists.
2. `Explore` agent maps the code the step will touch, if any exists.
3. If facts about a platform, policy or standard are needed, use `mattpocock-skills:research` and save the findings in `docs/specs/`.

Stop if a prerequisite or gate is missing.

#### Stage B: Design

4. If the step's behaviour is not fully specified, invoke `superpowers:brainstorming` and produce a design spec.
5. For module boundaries or new interfaces, invoke `mattpocock-skills:codebase-design`. For data models, `mattpocock-skills:domain-modeling`.
6. If the step changes architecture, write an ADR.
7. If the step touches cryptography or the protocol, `crypto-reviewer` reviews the design now, before any code.
8. If the step changes a trust boundary, `security-auditor` writes the threat model update now and the lead agent commits it.
9. Run `mattpocock-skills:grilling` on every ADR, every protocol or cryptography design, and any design the owner marks high risk. The lead agent answers the questions and records the answers in the design. Only questions about a decision in section 0.5 go to the owner. A fresh subagent with the `mentor` skill then checks the answers.
10. A fresh subagent that did not write the design checks it, unless `crypto-reviewer` reviewed the whole design in item 7. The lead agent settles every objection and the checker confirms it, or the owner decides. The lead agent then approves the design and records why. The owner approves it if section 0.5 reserves the decision.

Stop if design reviewers report a Critical or High issue that is not resolved in the design.

#### Stage C: Plan

11. Invoke `superpowers:writing-plans`. The `Plan` agent may draft. The plan (appendix B) lists tasks in order, the builder agent for each task, tests to write first, acceptance criteria, the reviews required in stage H, performance checks and documentation updates.
12. A fresh subagent checks the plan against the step, the design and the Definition of Ready (section 2.11). The lead agent settles every objection and the checker confirms it, or the owner decides. The lead agent then approves the plan and records the result in it.

#### Stage D: Isolate

13. Invoke `superpowers:using-git-worktrees` and create the step branch.
14. Push the branch and open a draft pull request with the template in appendix C, linked to the step issue.

#### Stage E: Build

15. Invoke `superpowers:subagent-driven-development` (or `superpowers:executing-plans` for small steps the lead agent does itself), as section 1.7 sets out.
16. Each builder agent works under `superpowers:test-driven-development`: write the failing test, see it fail, write the minimum code, see it pass, refactor. Tests that fail during this red step are expected and do not trigger stop rule 1.
17. Builders apply the simplicity ladder (section 2.4) and the language standards (section 2.3).
18. Any unexpected failure goes through `superpowers:systematic-debugging` before a fix is attempted.
19. Small commits, each passing `just check`.

Stop if the same fix fails three times. That points to a design problem: return to stage B.
Stop if the work grows beyond the plan. Return to stage C.

#### Stage F: Document

20. Update code documentation, specs, ADR status, threat model, runbooks and changelog as the plan lists. Documentation is part of the change and is reviewed in stage H.
21. Text for external readers goes through `humanizer`. Larger documents are drafted by `voltagent-biz:technical-writer`.

#### Stage G: Verify

22. Run `just check` in full, plus the step's integration and network emulation tests.
23. Push. CI on the draft pull request must be green.
24. Invoke `superpowers:verification-before-completion`. Record the exact commands, outputs and CI run links in the pull request as evidence.

Stop if anything fails. Fix through stage E.

#### Stage H: Review

25. Invoke `superpowers:requesting-code-review`.
26. Run the reviews below. Reviews marked "parallel" start together with `superpowers:dispatching-parallel-agents`.

Independence rules for every review:

- Each review runs in a fresh subagent that did not build the change. The lead agent never reviews code it wrote itself.
- Agent reviews use the named agent. Skill reviews (`code-review`, `security-review`, `simplify`, `ponytail:ponytail-review`, platform and design skills) are run by a fresh `general-purpose` reviewer subagent that loads the skill.
- Each reviewer receives the diff, the design spec, the plan, the relevant ADRs and the CI results, never the builder's own summary.
- Reviewers work in a disposable worktree of the pull request head (`.worktrees/review-*`), where the step 1.4 hook blocks commits, pushes and file writes. After each review the lead agent runs `git status` in the review worktree and the builder worktree, and checks that the remote branch head has not moved. Any change is discarded and recorded in the pull request as a process violation.
- Reviewers report findings. They do not fix them.

| Order | Review | Run by | Mandatory when |
|---|---|---|---|
| R1 | Correctness review | `general-purpose` subagent with the `code-review` skill (level per section 1.5) | Always |
| R2 (parallel) | Security review | `security-auditor`, plus a `general-purpose` subagent with the `security-review` skill | The change touches network input, parsing, authentication, authorisation, cryptography, key storage, privileges, IPC, file system access, installers, updates, dependencies, infrastructure or the threat model |
| R2 (parallel) | Cryptography review | `crypto-reviewer` | The change touches cryptography, the protocol, pairing, sessions or key storage |
| R2 (parallel) | Architecture review | `architecture-reviewer` | Always for core, server and FFI code and for ADR or spec changes. Other areas when they add a module or public interface |
| R2 (parallel) | Performance review | `performance-analyst` | The change touches capture, encoding, transport, rendering, input, file transfer, or a server hot path |
| R2 (parallel) | Maintainability review | `general-purpose` subagent with `simplify` (in the write-blocked review worktree, so it reports instead of editing) and `ponytail:ponytail-review` | Always |
| R2 (parallel) | Platform review | `general-purpose` subagent with `android-senior`, `apple-design`, `mobile-uiux-senior` or `devops-pro` as relevant | The change touches that platform or infrastructure |
| R2 (parallel) | User experience review | `general-purpose` subagent with `ux-critic` | The change adds or changes a screen |
| R2 (parallel) | Licence review | `voltagent-biz:license-engineer` | A dependency is added or changed |

27. Collect all findings in one list with severities (section 4.1).

#### Stage I: Fix

28. Invoke `superpowers:receiving-code-review`. Builders fix every Critical and High finding. Medium findings are fixed, or recorded as issues with a reason and a target step if the judge agrees, and the summary to the owner lists them. Leaving a security finding open needs the owner's agreement, and it is tracked privately (section 2.10). Low findings are optional.
29. Re-run stage G. Re-run every review that reported a fixed finding, so the original reviewer confirms the fix.

Stop if a Critical or High finding cannot be fixed within the step. Escalate to the owner.

#### Stage J: Judge

30. Dispatch `development-judge` with: the plan and acceptance criteria, the diff, the CI results and other evidence from stage G, and every review report with its resolution.
31. The judge scores the step with the rubric in appendix D and returns PASS, CONDITIONAL PASS, FAIL or NOT VERIFIED. For each open Medium finding it states whether it agrees that the finding stays open.

Stop on FAIL or NOT VERIFIED. FAIL returns to the stage the judge names. NOT VERIFIED means evidence is missing: supply it and re-judge. After a CONDITIONAL PASS, the judge confirms that every condition is met and returns PASS before the merge.

#### Stage K: Merge

32. Invoke `superpowers:finishing-a-development-branch`.
33. Mark the pull request ready for review. No content changes are allowed after stage J. Any new commit, including one pushed by `/ship` or made while `/steward` handles comments, returns the step to stage G and needs the judge again. The owner may use `/steward` to watch CI.
34. CI must pass on the final commit, and the lead agent runs the ruleset check (section 2.10).
35. The lead agent merges as section 2.10 sets out, then sends the owner a short summary: what changed, evidence, open Medium issues, judge verdict. The owner merges instead if section 0.5 reserves the change.
36. Post-merge: `main` CI green, branch and worktrees removed, step issue closed and roadmap updated by `voltagent-biz:project-manager`.

### 3.2 Steps that produce documents or carry out activities

This covers research, ADRs and specifications, spikes, legal and policy work, external tests, drills, beta operations and launch activities.

| Stage | Applies | How |
|---|---|---|
| A Prepare | Yes | As in 3.1 |
| B Design | When the step is itself a design | As in 3.1, including crypto and security review of designs |
| C Plan | Yes, short form | Goal, deliverable, who does it, reviewers, acceptance criteria. Approved as in 3.1. |
| D Isolate | Yes | Branch and draft pull request for the files the step produces (`docs/` or `spike/` branch) |
| E Build | Adapted | Spikes follow `mattpocock-skills:prototype` with reproducible measurements. Activities follow their plan. No TDD requirement. |
| F Document | Yes | The deliverable itself: document, report or evidence record |
| G Verify | Yes | Formatting, lint, licence and secret checks on every committed file. Measurements re-run once by someone other than the author where the step produces numbers. |
| H Review | Yes | The reviewers named in the step's table, under the same independence rules |
| I Fix | Yes | As in 3.1 |
| J Judge | Yes | Rubric categories that do not apply are marked N/A with a reason (appendix D) |
| K Merge | Yes | As in 3.1 |

Evidence from activities outside the repository (penetration test reports, drill timings, beta metrics, store review results) is stored in `docs/evidence/`, or as a reference to a private location for confidential reports, so the judge and the owner can check it.

---

## 4. Quality gates, severity rules and stop rules

### 4.1 Finding severity

| Severity | Meaning | Handling |
|---|---|---|
| Critical | Exploitable security flaw, data loss, crash on untrusted input, licence violation, secret exposure | Blocks merge. Work on the step stops until fixed. Owner informed at once. |
| High | Serious bug, security weakness, broken compatibility, budget breach | Blocks merge. |
| Medium | Real defect with limited impact, maintainability problem | Fix in the step, or open an issue with a reason and a target step if the judge agrees. A security finding stays open only if the owner agrees, and is tracked privately (section 2.10). |
| Low | Minor issue, style | Optional. |
| Info | Observation (the judge reports this as Note) | None. |

### 4.2 Gate types

| Gate | Where | Passed when |
|---|---|---|
| Design gate | End of stage B | Approved (section 0.5), no open Critical or High design findings |
| Plan gate | End of stage C | Approved by the lead agent |
| Check gate | Stage G and CI | Every automated check green |
| Review gate | End of stage I | No open Critical or High findings, all mandatory reviews done |
| Judge gate | Stage J | PASS on the head commit. A CONDITIONAL PASS becomes a PASS once the judge has confirmed its conditions |
| Merge gate | Stage K | All above, CI green, judge PASS on the head commit, merged as section 2.10 sets out |
| Phase gate (G1 to G10) | End of each phase | Phase acceptance criteria met, gate record written, judge PASS on the phase (a CONDITIONAL PASS counts only after its conditions are met and the judge re-scores the phase as PASS), signed by the lead agent, or by the owner for G10 |
| Release gate | Every release (section 4.5) | Release criteria met, release record written, judge PASS, owner sign-off |

### 4.3 Stop rules

Work on the affected step stops immediately when any of these happens:

1. A test or CI check fails from stage G onward, or on `main` at any time. (Failing tests written first in stage E are expected.)
2. A Critical or High finding is open.
3. The judge returns FAIL or NOT VERIFIED.
4. A banned licence outside what section 2.5 allows, copied copyleft code, or an unapproved dependency is found.
5. A secret, key or credential is found in the repository or its history. Rotate the credential first, then remove it from history, then continue.
6. A budgeted performance metric is more than 10% worse than baseline without an approved ADR.
7. A change breaks compatibility with the previous protocol version or the previous app release without a version bump and migration plan.
8. The same fix fails three times.
9. The work exceeds the approved plan.
10. Any agent reports that it is unsure whether a security property holds.
11. More than three tests are quarantined.

When work stops, the lead agent:

1. records the stop in the pull request (what failed, evidence). If it concerns a live secret or an unreleased security fix, the detail is recorded privately and the pull request says only that work has stopped (section 2.10)
2. runs `superpowers:systematic-debugging` to find the root cause
3. proposes the fix or the return point (design, plan or build)
4. resumes only after the owner agrees, and re-runs every stage from the return point.

Rules 1, 2 and 3 do not wait for the owner when the work is not merged. The lead agent finds the cause, fixes it, and repeats the stages from the return point. The reviewer who reported a finding confirms the fix, and the checks and the judge still have to pass. The owner hears about a Critical finding at once, and about the rest in the next summary. The lead agent still stops and asks if the fix needs a change to the approved plan or if any other stop rule applies, for example because the fix has failed three times, a secret has leaked, `main` is broken or a released version is affected. If its latest merge broke `main`, it may first undo that merge as section 2.10 describes.

Work across the whole project stops when:

- `main` is red for more than one working day
- a Critical security issue affects a released version (follow the incident runbook from Phase 9)
- a phase gate fails twice (the owner reviews the phase plan with `mentor` and `voltagent-biz:product-manager` before continuing).

### 4.4 Phase gate procedure

At the end of every phase:

1. `voltagent-biz:project-manager` confirms every step is merged and lists any open Medium issues.
2. `improve` runs a read-only audit of the whole codebase. Its findings are triaged by severity. The lead agent also lists the `shortcut:` markers and opens an issue for each one whose limit has been reached (section 1.7).
3. `security-auditor` reviews the phase as a whole against the threat model.
4. `architecture-reviewer` checks the phase against all ADRs. The lead agent runs the ruleset check (section 2.10), and has a helper agent try the merge command with a commit that does not exist, which the guard must refuse because helper agents never merge. It repeats that test after a Claude Code update that changes hooks or agents.
5. `performance-analyst` runs the full benchmark suite and checks both the absolute budgets in section 2.8 and regressions against the last signed-off baseline.
6. For Phases 3, 5, 7 and 8, the owner runs `/code-review ultra` on `main`.
7. The lead agent writes `docs/gates/GN.md` with all evidence. The record counts merges without a PASS, undone merges, and Critical or High defects found after a merge. ADR 0002 says at which counts the owner decides whether the lead agent keeps merging.
8. `development-judge` evaluates the phase against its acceptance criteria and checks those counts.
9. The lead agent signs the gate record and sends the owner a summary. The owner signs G10.
10. After sign-off, `performance-analyst` produces the new baseline and the lead agent commits it. The next phase may start.

### 4.5 Release gate

Every release (beta, stable or hotfix) passes this gate, recorded in `docs/gates/release-vX.Y.Z.md`:

1. Every step in the release is merged with a judge PASS.
2. Section 4.4 steps 2 to 5 run on the release candidate.
3. The owner runs `/code-review ultra` on the release commit. Critical and High findings are fixed.
4. Compatibility tests against the previous release and upgrade tests pass (section 2.7).
5. All artefacts are signed, notarised where required, and their signatures verified on a clean machine.
6. Staged rollout plan and rollback procedure confirmed.
7. `development-judge` PASS on the release evidence.
8. The owner signs the release record and starts the rollout.

Server-only deploys are releases too. For them, item 4 means compatibility with every app version still supported, and item 5 applies to container images.

Variants:

- Beta builds: items 2 and 3 run on the first beta build and then at least every 14 days. All other items run on every build.
- Emergency release for an actively exploited Critical vulnerability: the owner may defer items 2 and 3 to a post-release record with a deadline of 5 working days, written in the release record before rollout. Items 1 and 4 to 8 are never deferred. The fix itself still passes the section 3.1 workflow, including the judge.

Otherwise hotfixes may compress the timetable but not skip an item.

---

## 5. Phase 1: Repository and engineering infrastructure

### Objective and scope

Create the repository, project agents, hooks, protections, tooling, CI and templates, so that every later step runs inside the process this guide defines. In scope: repository, CI, local tooling, project agents, document templates, test machines. Out of scope: any product code.

### Prerequisites

- This guide approved by the owner.
- The project's own GitHub account on the free plan, with the repository public so that rulesets are available (section 2.10).
- Access to a Windows machine or virtual machine with an interactive session (needed from Phase 2 for capture tests).

### Steps

Steps 1.1 to 1.4 build the process tools themselves, so they run before branch protection exists and are reviewed by `development-judge` and, once created, the new reviewer agents. Steps 1.5 to 1.7 and 1.11 are bootstrap steps: they use section 3.1, but stages E and G use only the checks that exist at that point. Once step 1.7 lands, the gate-proof pull requests re-verify them. Every step from 1.8 to 1.10 and every later phase uses section 3 in full.

| Step | Task | Builder | Skills | Reviewers |
|---|---|---|---|---|
| 1.1 | Initialise git in `remote-desktop/`, add `.gitignore`, README, proprietary licence notice, `CHANGELOG.md`, and the existing `docs/` and `spikes/` as they are. Create the private GitHub repository and push `main`. | Lead agent | none | `development-judge` (nothing sensitive committed, `.gitignore` covers build output, keys and local settings) |
| 1.2 | Write the project `CLAUDE.md`: points to this guide, lists the stop rules, the licence ban, the review order and independence rules, and the rules on merging and on never weakening gates (changed by ADR 0002). | Lead agent | `humanizer` | `development-judge` |
| 1.3 | Create the eleven project agents in `.claude/agents/` from the template in appendix A. | Lead agent | none | `development-judge` (each definition for clarity, safety and tool limits) |
| 1.4 | Claude Code hooks: block direct pushes to `main` and force pushes, block writing files that look like secrets or keys, remind the agent to run `just check` before commits, and block `git push`, `git commit` and file-writing commands when the working directory is a review worktree (`.worktrees/review-*`). The step 1.4 commit is pushed before the push hook is switched on. | Lead agent | `update-config` | `security-auditor`, `development-judge` |
| 1.5 | Repository protection: rulesets for `main`, `release/*` and all tags as in section 2.10, required approvals set to 0 while the owner is the only human, signed commits, CODEOWNERS (owner for everything). | `devops-engineer` | `devops-pro` | `security-auditor` |
| 1.6 | Runs after step 1.11. `rust-toolchain.toml`, pinned nightly for fuzzing and Miri, `justfile` with `check` and `check-all`, formatter and lint configuration, `deny.toml` with the licence policy, `gitleaks` configuration, pre-commit hooks. `just check` also covers each spike, and refuses `netem` as a normal or build dependency of a product crate. Development dependencies are allowed, because tests need it. `deny.toml` allows for our own unpublished crates, which carry the proprietary licence. This step fixes whatever the new checks find in `tools/netem` and the spike, and adds its files to the locked list in ADR 0002. | `rust-core-engineer` | `superpowers:test-driven-development` (tests that `just check` fails on each planted violation) | Section 3.1 reviews, `ponytail:ponytail-review` |
| 1.7 | CI on GitHub Actions: `just check-all` on macOS, Windows and Linux runners, Semgrep, CodeQL where supported, `actionlint`, caching, required status checks added to the ruleset file. The owner applies them to the live ruleset (section 2.10) after each check has run once, with GitHub Actions as the expected source. Nightly workflow for advisories. The plan decides whether a branch must contain the latest `main` before it merges, shows that the agents' token can read check results, makes the guard refuse a merge when no check has run, and says who repeats a failed run, because the token has Actions read only. The owner merges every change to a workflow, updates of pinned actions included. Auto-merge stays off. The step adds its files to the locked list in ADR 0002. | `devops-engineer` | `devops-pro` | `security-auditor` (workflow permissions, actions pinned to commit hashes, no secrets in logs or for fork pull requests) |
| 1.8 | Templates: ADR, design spec, step plan (appendix B), gate record, release record, runbook, threat model, evidence record, pull request (appendix C), issue templates. | `voltagent-biz:technical-writer` | `humanizer` | `development-judge` |
| 1.9 | Roadmap tracking: one GitHub issue per step for all phases (Phases 4 to 10 may start as one issue per step with a short description and are refined at the start of their phase), a project board with phase columns, labels for severity and area. The owner creates the board, because the agents' token cannot. Two dated issues cover renewals: the agents' token (expires 12 March 2027) and the interaction limit (expires 12 June 2027). | `voltagent-biz:project-manager` | none | `development-judge` (every step in this guide has an issue) |
| 1.10 | Test machine inventory: self-hosted runners for capture and end-to-end tests (a Mac with Screen Recording granted, a Windows machine with a logged-in session). Hosted runners cannot grant macOS screen capture permission and may lack a desktop session on Windows. GitHub advises against self-hosted runners on public repositories, so no job that a pull request from a fork can start ever runs on them. The machines are isolated and hold no credentials beyond the runner's own. | `devops-engineer` | `devops-pro` | `security-auditor` (runner isolation, no production secrets on runners) |
| 1.11 | Runs before step 1.6, because the checks fail on a workspace with no crates. Create the root Rust workspace and move the spike 1 link emulator into `tools/netem` as a small library with its own tests, so later phases share it. The plan records the Rust version used, because `rust-toolchain.toml` arrives in step 1.6. | `rust-core-engineer` | `superpowers:test-driven-development` | Section 3.1 reviews |

### Testing

- Steps 1.6 and 1.7: four gate-proof pull requests, each containing one planted problem: a formatting error, a clippy warning, a GPL dependency, a fake secret. CI must fail on each. They are closed without merging and linked in the gate record.
- Step 1.4: each hook triggered once on purpose and shown to block.
- Step 1.11: unit tests for bandwidth, delay, loss and queue behaviour of the emulator.

### Code quality and static analysis

All tools from section 2.3 installed and running in CI, even though there is little code yet.

### Reviews and judge

As in the steps table. Steps 1.5 onward also get the full section 3.1 reviews and a judge verdict.

### Security

- Protection verified: a direct push to `main` and a force push are both rejected, and a pull request cannot merge with a failing check.
- CI workflows use least-privilege `permissions`, actions pinned to commit hashes, no secrets available to pull requests from forks.
- Hooks from step 1.4 tested.

### Performance

`just check-all` on the workspace completes in under 5 minutes in CI.

### Architecture and maintainability

`architecture-reviewer` confirms the repository layout matches section 2.1 and that no product scaffolding was created early.

### Documentation

Project `CLAUDE.md`, templates, `docs/toolchains.md`, runner inventory, gate record G1.

### Git

Steps 1.1 to 1.4 are committed directly to `main` before protection exists, each as one reviewed commit. From step 1.5 onward every change goes through a pull request.

### Gate G1: acceptance criteria

- Repository exists. Rulesets for `main`, `release/*` and tags active. Direct and force pushes rejected.
- The four gate-proof pull requests each failed on their planted problem.
- CI green on all three operating systems.
- Eleven project agents exist and passed `development-judge` review.
- Hooks work.
- Templates exist and every step in this guide has an issue.
- Self-hosted runner plan documented.
- `development-judge` PASS on the phase. The lead agent signs G1.

---

## 6. Phase 2: Architecture, security design and technical spikes

### Objective and scope

Settle every decision the core depends on, with evidence: transport library, hardware encoding approach, rendering approach, Windows feasibility, module structure, threat model and protocol. In scope: spikes (throwaway), ADRs, specifications. Out of scope: product code.

### Prerequisites

- G1 passed.
- Windows test machine available.
- Apple Developer Program membership active.

### Steps

| Step | Task | Builder | Skills | Extra reviewers |
|---|---|---|---|---|
| 2.1 | Spike 1b: libwebrtc against str0m with the same emulator and workloads as spike 1. Compare startup, estimate stability and freezes. Write ADR: transport library. | `rust-core-engineer` | `mattpocock-skills:prototype` | `performance-analyst`, `architecture-reviewer` |
| 2.2 | Spike: VideoToolbox hardware H.264 with intra refresh, first frame sent small then refined. Write ADR: encoding and keyframe policy. | `macos-swift-engineer` | `mattpocock-skills:prototype` | `performance-analyst` |
| 2.3 | Spike: Flutter remote view with native texture rendering, and the delay from a mouse move to the updated frame on screen. Write ADR: rendering path. | `flutter-ui-engineer` | `mattpocock-skills:prototype` | `performance-analyst` |
| 2.4 | Spike: Windows host basics (DXGI capture, Media Foundation hardware encoding, `SendInput`, a SYSTEM service starting a session helper, secure desktop capture). Write ADR: Windows host architecture. | `windows-host-engineer` | `mattpocock-skills:prototype` | `security-auditor` (privilege model) |
| 2.5 | Platform and policy research: Apple Persistent Content Capture entitlement request submitted, macOS 26 permission behaviour, Google Play accessibility declaration rules (for later), code signing route for a UK company. | Lead agent | `mattpocock-skills:research` | `voltagent-biz:legal-advisor`, `development-judge` |
| 2.6 | Architecture specification: crates and their dependency direction, FFI boundary, platform port interfaces (capture, encoder, input, key store), process model per platform. ADRs for each decision. | Lead agent with `Plan` | `superpowers:brainstorming`, `mattpocock-skills:codebase-design`, `mattpocock-skills:domain-modeling` | `architecture-reviewer`, `mentor` |
| 2.7 | Threat model v1: assets, actors (including a compromised server and tech support scammers), trust boundaries, STRIDE analysis per boundary, mitigations mapped to steps. | `security-auditor` drafts, lead agent edits | `superpowers:brainstorming` | `crypto-reviewer`, `mentor` |
| 2.8 | Consumer connect flow and host consent design: how a first-time user starts a session with a one-time code, what the host user sees and approves, warnings against scams, unattended pairing flow. Low-fidelity prototypes. This feeds the protocol (2.9) and host screens (5.11, 6.7). Includes the design system draft (section 1.7). | Lead agent, `voltagent-biz:ux-researcher` | `superpowers:brainstorming`, `ui-ux-pro-max:ui-ux-pro-max`, `mobile-uiux-senior`, `apple-design`, `mattpocock-skills:prototype` | `general-purpose` with `ux-critic`, `security-auditor` (scam resistance) |
| 2.9 | Protocol and cryptography specification v1: identity keys, pairing, PAKE for one-time codes, DTLS fingerprint binding, session resumption, message schema and versioning, downgrade protection. | Lead agent | `superpowers:brainstorming`, `mattpocock-skills:grilling` | `crypto-reviewer`, `security-auditor` |
| 2.10 | Performance budgets and benchmark plan revised with spike data (section 2.8 table updated by ADR), with separate budgets for software encoding (used in Phase 3) and hardware encoding (from Phase 5). | `performance-analyst` reports, lead agent writes ADR | none | `architecture-reviewer` |
| 2.11 | Legal questions list for a lawyer: codec licensing for OpenH264 and OS encoders, terms, privacy, UK GDPR, and the licence notice of the public repository (ADR 0001). | `voltagent-biz:legal-advisor` | `legal-risk-assessment`, `humanizer` | none |

### Testing

Spikes carry minimal tests by design. Their measurements must be reproducible: each spike README lists the exact commands, machine and results, and raw outputs are committed.

### Code quality and static analysis

Spike code is exempt from coverage thresholds but must pass formatting, lint and licence checks so that nothing banned enters the repository.

### Reviews

Every ADR and specification goes through stage B review. Protocol and threat model: `crypto-reviewer` and `security-auditor` both, then `mattpocock-skills:grilling`, then `mentor`.

### Judge

`development-judge` evaluates each ADR for evidence quality (does the data support the decision) and the phase as a whole.

### Security

Threat model and protocol specification have no open Critical or High findings. Every mitigation in the threat model maps to a step in Phases 3 to 9.

### Performance

Each spike produces numbers against the section 2.8 budgets. Budgets are confirmed or revised by ADR.

### Architecture and maintainability

`architecture-reviewer` confirms the specification has no circular dependencies, platform code sits behind ports, and the FFI surface is minimal.

### Documentation

ADRs 0001 onward, architecture specification, threat model v1, protocol specification v1, spike READMEs, legal questions list, gate record G2.

### Git

Spikes on `spike/` branches, merged only as documents and spike folders. Specifications and ADRs on `docs/` branches.

### Gate G2: acceptance criteria

- ADRs accepted for transport, encoding, rendering, Windows host, architecture, and budgets.
- Connect flow and host consent design approved.
- Threat model v1 and protocol specification v1 approved, no open Critical or High findings.
- Apple entitlement request submitted (outcome may still be pending).
- Legal questions sent to a lawyer.
- `development-judge` PASS. The lead agent signs G2.

Stop the project and re-plan with `mentor` and `voltagent-biz:product-manager` if a spike shows a budget cannot be met on any available approach.

---

## 7. Phase 3: Core engine

### Objective and scope

Build the shared Rust core to production quality, test-first, with a two-peer test harness that runs the full pipeline under emulated networks. In scope: everything in `core/` and `tools/`. Out of scope: platform hosts, apps, server.

### Prerequisites

- G2 passed. Protocol specification and architecture specification approved.
- The owner has decided whether the repository stays public or becomes private on a paid plan, recorded in an ADR that updates ADR 0001. No product core code is pushed before that.

### Steps

Steps are in dependency order. Each runs the full section 3.1 workflow. Skills: the section 3.1 sequence for every step, plus `mattpocock-skills:codebase-design` when a crate's public interface is first defined.

| Step | Task | Builder | Mandatory reviewers (beyond R1 and maintainability) |
|---|---|---|---|
| 3.1 | Two-peer integration harness on `tools/netem`, with the link profiles and workloads from spike 1. It starts with the emulator and a raw UDP loopback test, and each later step extends it with its own crate, so the full pipeline exists by step 3.10. | `qa-engineer` | `performance-analyst` |
| 3.2 | `core/proto`: message schema, version negotiation, encoding and decoding, fuzz targets | `rust-core-engineer` | `security-auditor`, `crypto-reviewer`, `architecture-reviewer` |
| 3.3 | `core/crypto`: identity keys, key store port, signing and verification, PAKE, fingerprint binding | `rust-core-engineer` | `crypto-reviewer`, `security-auditor`, `code-review` at `max` |
| 3.4 | `core/transport`: wrapper around the chosen WebRTC library, channels as specified, ICE and TURN configuration | `rust-core-engineer` | `security-auditor`, `performance-analyst`, `architecture-reviewer` |
| 3.5 | `core/session`: sans-IO session state machine, authentication flows, permission profiles, reconnection and resumption | `rust-core-engineer` | `crypto-reviewer`, `security-auditor`, `code-review` at `max` |
| 3.6 | `core/media`: capture and encoder ports, adaptive controller (bitrate, frame rate, resolution with hysteresis), keyframe policy, idle handling, cursor channel | `rust-core-engineer` | `performance-analyst`, `architecture-reviewer` |
| 3.7 | `core/input`: event model, keyboard scan codes and characters, ordering and stuck-key protection | `rust-core-engineer` | `security-auditor` (input injection limits) |
| 3.8 | `core/transfer`: chunked file transfer, hashes, resume, path safety, priority below video | `rust-core-engineer` | `security-auditor` (path traversal, overwrite rules), `performance-analyst` |
| 3.9 | Clipboard text sync | `rust-core-engineer` | `security-auditor` |
| 3.10 | `core/ffi`: C ABI for native hosts and `flutter_rust_bridge` bindings, error mapping, memory ownership rules | `rust-core-engineer` | `security-auditor` (`unsafe` review), `architecture-reviewer` |

### Testing

- Unit and property tests for every crate, thresholds from section 2.7.
- Fuzz targets for every decoder of untrusted data (3.2, 3.4 for SDP and signalling data, 3.5, 3.8, 3.9). Before G3, each target runs at least 8 hours in total with no crash.
- Mutation testing on 3.3 and 3.5. Surviving mutants are explained or killed with new tests.
- Integration: full sessions between two in-process peers on every link profile, including reconnection after a link drop.
- Miri runs on crates with `unsafe` code where Miri supports the operations.

### Code quality and static analysis

Section 2.3 rules. `cargo-geiger` report reviewed: `unsafe` only in `core/ffi`.

### Security

- `crypto-reviewer` confirms the implementation matches the protocol specification line by line.
- `security-auditor` confirms each threat model mitigation assigned to Phase 3 is implemented and tested.
- No panics reachable from network input (fuzzing and review evidence).

### Performance

`performance-analyst` runs the network emulation suite on each media or transport change and at the gate. Phase 3 uses software encoding, so the software-encoding budgets from the step 2.10 ADR apply. Hardware-encoding budgets apply from Phase 5.

### Architecture and maintainability

`architecture-reviewer` confirms crates follow the dependency direction in the architecture specification, ports are used for all platform services, and the public API of each crate is documented.

### Documentation

Rustdoc for all public items, protocol specification updated to match the code exactly, threat model mitigations marked as implemented, gate record G3.

### Git

Standard (section 2.10). One branch and pull request per step. Protocol changes bump the protocol version in the same pull request.

### Gate G3: acceptance criteria

- All Phase 3 steps merged.
- Coverage, fuzzing and mutation targets met.
- Network emulation suite meets the software-encoding budgets on all profiles, including the 256 kbit/s profile with no keyframe loops.
- `/code-review ultra` on `main` run by the owner, Critical and High findings fixed.
- `improve` audit triaged.
- `development-judge` PASS. The lead agent signs G3.

---

## 8. Phase 4: Backend services and staging infrastructure

### Objective and scope

Build the rendezvous and API service and the staging environment it runs in. In scope: accounts, devices, pairing records, signalling, presence, TURN credentials, audit log, staging infrastructure, monitoring. Out of scope: production infrastructure (Phase 9), organisations and SSO (later roadmap).

### Prerequisites

- G3 passed (the server reuses `core/proto` and `core/crypto`).

### Steps

| Step | Task | Builder | Skills | Mandatory reviewers |
|---|---|---|---|---|
| 4.1 | Data model and schema: users, devices and public keys, pairings and permission profiles, sessions metadata, audit events. Migrations with rollback tests. | `backend-engineer` | `mattpocock-skills:domain-modeling` | `security-auditor`, `architecture-reviewer` |
| 4.2 | Service skeleton: configuration, health checks, structured logging without personal data, error handling | `backend-engineer` | | `architecture-reviewer` |
| 4.3 | Account sign-up and sign-in (OPAQUE or Argon2id per ADR), email verification, multi-factor authentication (TOTP and passkeys) | `backend-engineer` | | `security-auditor`, `crypto-reviewer`, `code-review` at `max` |
| 4.4 | Device registration and pairing records (public keys only), revocation | `backend-engineer` | | `security-auditor`, `crypto-reviewer` |
| 4.5 | Signalling over WebSocket, presence, connection brokering, one-time code flow support | `backend-engineer` | | `security-auditor`, `performance-analyst` |
| 4.6 | Abuse controls: rate limits per device, account and source address, lockouts, ID enumeration protection | `backend-engineer` | | `security-auditor` |
| 4.7 | TURN: short-lived credential issuing, coturn configuration, region selection | `backend-engineer`, `devops-engineer` | `devops-pro` | `security-auditor` |
| 4.8 | Audit log: append-only, hash-chained, retention job | `backend-engineer` | | `security-auditor` |
| 4.9 | Staging environment: servers, TLS, reverse proxy, container deployment, PostgreSQL with backups and a tested restore, TURN relays, monitoring and alerting, deployment pipeline from `main`. The owner and the lead agent review the agents' token first (ADR 0002) | `devops-engineer` | `devops-pro`, `devops-guide` for steps the owner performs | `security-auditor` |
| 4.10 | Code signing and signed builds: Apple Developer ID certificates and notarisation, Windows signing for a UK company (Artifact Signing or an OV certificate), signing in CI only, development builds of hosts and apps produced and signed by CI. Signing secrets for development builds live in a GitHub environment that only `main` may use and that needs the owner's approval. Step 9.5 defines the one for releases, which are built from tags. GitHub sees the owner and the agents as one user, so self-review stays allowed there and the agents' token never gets Deployments write. The step adds its files to the locked list in ADR 0002. | `devops-engineer` | `devops-pro`, `devops-guide` for steps the owner performs | `security-auditor`, `crypto-reviewer` |

### Testing

- Unit and property tests per section 2.7. Fuzz targets for signalling message handling.
- Integration tests against a real PostgreSQL in containers.
- Migration tests: every migration applies and rolls back cleanly on a copy of the previous schema.
- Load test of signalling and presence on staging (k6 or similar) at ten times the beta size. The owner sets the beta size (concurrent online devices and concurrent sessions) in the step 4.5 plan.
- End-to-end: two core peers connecting through staging signalling and TURN.

### Code quality and static analysis

Section 2.3 rules, plus SQL reviewed for injection risk (queries built only through the query library's parameter binding).

### Security

- OWASP ASVS level 2 checklist completed for the service, gaps recorded as findings.
- Dynamic scan (OWASP ZAP baseline) against staging, no High findings.
- `security-auditor` confirms the server can never read session content or approve unattended access without device keys (the principle in the study, section 6).
- Secrets only in the deployment secret store, never in the repository or images.

### Performance

Signalling latency and memory per connection measured, budgets set by ADR in this phase. TURN relay throughput measured on the chosen server size.

### Architecture and maintainability

`architecture-reviewer` confirms protocol types are shared with `core/proto` and not duplicated.

### Documentation

API reference, deployment runbook, backup and restore runbook, TURN runbook, threat model updated, gate record G4.

### Git

Infrastructure changes go through pull requests like code. Staging deploys only from `main`.

### Gate G4: acceptance criteria

- Staging running, monitored, with a successful restore test.
- Signed development builds produced by CI.
- Two core peers complete sessions through staging, direct and through TURN, including over TLS on port 443.
- ASVS checklist and dynamic scan with no open Critical or High findings.
- `development-judge` PASS. The lead agent signs G4.

---

## 9. Phase 5: Host agents for macOS and Windows

### Objective and scope

Build the host side on macOS and Windows: capture, hardware encoding, input injection, key storage, background services, permissions, unattended access, installers and signed updates. Out of scope: Android and iOS hosts.

### Prerequisites

- G4 passed. Windows and macOS ADRs from Phase 2 accepted.
- Signing from step 4.10 in place.
- Apple entitlement outcome known. If Apple has denied or not yet granted the Persistent Content Capture entitlement, an ADR decides the fallback before step 5.4 (for example clear re-approval prompts for home users and MDM guidance for business users).

### Steps

| Step | Task | Builder | Skills | Mandatory reviewers |
|---|---|---|---|---|
| 5.1 | macOS capture (ScreenCaptureKit, NV12, idle frames) and VideoToolbox encoder behind the core ports | `macos-swift-engineer` | | `performance-analyst` |
| 5.2 | macOS input injection, keyboard layouts, permission onboarding flow (Screen Recording, Accessibility) | `macos-swift-engineer` | `apple-design` | `security-auditor`, `ux-critic` |
| 5.3 | macOS key storage (Keychain, Secure Enclave where available) behind the key store port | `macos-swift-engineer` | | `crypto-reviewer`, `security-auditor` |
| 5.4 | macOS background operation: LaunchDaemon and LaunchAgent, XPC with caller validation, unattended access | `macos-swift-engineer` | | `security-auditor`, `code-review` at `max` |
| 5.5 | macOS login window access | `macos-swift-engineer` | | `security-auditor` |
| 5.6 | Windows capture (DXGI, fallback) and hardware encoders (Media Foundation, NVENC, AMF, Quick Sync, OpenH264 fallback) | `windows-host-engineer` | | `performance-analyst` |
| 5.7 | Windows SYSTEM service, session helper, secure desktop, `SendInput`, `SendSAS`, named pipe IPC with ACLs | `windows-host-engineer` | | `security-auditor`, `code-review` at `max` |
| 5.8 | Windows key storage (TPM via CNG where available, DPAPI fallback) | `windows-host-engineer` | | `crypto-reviewer`, `security-auditor` |
| 5.9 | Installers (signed MSI or MSIX, notarised macOS package), uninstall that removes services and keys | `windows-host-engineer`, `macos-swift-engineer`, `devops-engineer` | `devops-pro` | `security-auditor` |
| 5.10 | Signed update mechanism: signed manifest verified before install, rollback on failure | `rust-core-engineer`, `devops-engineer` | | `security-auditor`, `crypto-reviewer` |
| 5.11 | Native host session indicator and one-click disconnect that stay visible and work even when the app window is closed, following the step 2.8 design. The Flutter host screens in step 6.7 reuse this indicator and do not build their own. | `macos-swift-engineer`, `windows-host-engineer` | `apple-design`, `humanizer` for any text | `general-purpose` with `ux-critic`, `security-auditor` |

### Testing

- Unit tests for platform adapters where possible, integration tests on self-hosted runners with real capture.
- End-to-end on real machines: macOS host to macOS controller harness, Windows host to the same, across all link profiles, including UAC prompts, the Windows login screen, and the macOS login window.
- Upgrade test: install previous build, upgrade, confirm pairings and keys survive.
- Uninstall test: no services, scheduled tasks, keys or files left behind except documented logs.

### Code quality and static analysis

Section 2.3 rules for Swift, Rust, and any C++ wrappers. Windows binaries checked for required mitigations (Control Flow Guard, ASLR, DEP) by a CI step.

### Security

- `security-auditor` performs a local privilege review: which process runs with which rights, every IPC entry point, every file the service writes, and how a local unprivileged user could attack them.
- Keys never leave the platform key store in plain form.
- Unattended access requires the device key and a fresh authenticated account session, as specified.

### Performance

Section 2.8 budgets measured on real hardware: CPU on a static screen, memory, capture to decoded frame with hardware encoding, time to first frame.

### Architecture and maintainability

`architecture-reviewer` confirms platform code reaches the core only through the defined ports and FFI.

### Documentation

Host architecture per platform, permission and installation guides for users (`humanizer`), runbooks for signing and notarisation, threat model updated, gate record G5.

### Git

Standard (section 2.10). Platform code and its core changes go in the same pull request when they depend on each other.

### Gate G5: acceptance criteria

- Both hosts pass the end-to-end matrix on real hardware within budgets.
- Unattended access works on both platforms after reboot, including the login screen.
- Privilege review has no open Critical or High findings.
- `/code-review ultra` run by the owner, findings fixed.
- `development-judge` PASS. The lead agent signs G5.

---

## 10. Phase 6: Controller apps and user interface

### Objective and scope

Build the Flutter apps for Windows, macOS, Android and iOS: connect flow, remote view, input, file transfer, clipboard, screenshot, accounts, pairing, unattended device list, settings, host-side screens. The first market is consumers, so the connect flow must work for someone who has never used a remote desktop tool.

### Prerequisites

- G5 passed. Rendering ADR from Phase 2 accepted.

### Steps

| Step | Task | Builder | Skills | Mandatory reviewers |
|---|---|---|---|---|
| 6.1 | Turn the step 2.8 connect-flow design into clickable prototypes and run the usability test plan | Lead agent, `voltagent-biz:ux-researcher` | `superpowers:brainstorming`, `mobile-uiux-senior`, `apple-design`, `mattpocock-skills:prototype` | `ux-critic`, `security-auditor` (scam resistance of the flow) |
| 6.2 | App shell, navigation, state management, FFI integration | `flutter-ui-engineer` | | `architecture-reviewer` |
| 6.3 | Remote view rendering (native textures), scaling, multi-resolution handling | `flutter-ui-engineer` | | `performance-analyst` |
| 6.4 | Input capture: mouse, keyboard, shortcuts, touch gestures on mobile mapped to mouse actions | `flutter-ui-engineer`, `android-engineer`, `ios-engineer` | `mobile-uiux-senior` | `ux-critic`, `security-auditor` |
| 6.5 | File transfer, clipboard and screenshot screens | `flutter-ui-engineer` | | `ux-critic`, `security-auditor` |
| 6.6 | Accounts, sign-in, multi-factor setup, pairing, device list, permission profiles | `flutter-ui-engineer` | | `security-auditor`, `ux-critic` |
| 6.7 | Host-side app screens: incoming session approval, first-connection warnings, settings. The session indicator comes from step 5.11. | `flutter-ui-engineer` | `humanizer` for all warning text | `ux-critic`, `security-auditor` |
| 6.8 | Platform specifics: Android (`android-senior`), iOS (`apple-design`), store policy checks for both | `android-engineer`, `ios-engineer` | `android-senior`, `apple-design` | `security-auditor` |
| 6.9 | Accessibility (screen readers, contrast, scaling) and British English localisation | `flutter-ui-engineer` | `mobile-uiux-senior` | `ux-critic` |

### Testing

- Widget and unit tests at the section 2.7 threshold.
- End-to-end flows scripted on all four controllers against both hosts: first connection with a one-time code, unattended connection, file transfer both ways, reconnection after a network switch on mobile.
- Usability test with at least five people from the target market using the prototype or beta build, run by `voltagent-biz:ux-researcher`.

### Code quality and static analysis

`flutter analyze` clean, no logic in widgets, platform code under the Android and Apple standards.

### Security

- Sensitive screens excluded from screenshots and the app switcher where the platform allows.
- Tokens and keys only in the platform key store.
- Warning and consent texts reviewed by `security-auditor` for clarity against scam scenarios in the threat model.

### Performance

Input-to-display delay measured per controller platform against the budget from the rendering ADR. App start time and memory on the lowest supported phone recorded as a baseline.

### Architecture and maintainability

`architecture-reviewer` confirms the UI depends on the core only through the generated bindings, with no protocol logic in Dart.

### Documentation

User guide (getting started, connecting, unattended access, file transfer), drafted by `voltagent-biz:technical-writer`, edited with `humanizer`. Gate record G6.

### Git

Standard (section 2.10). Generated binding code is committed together with the core change that produced it.

### Gate G6: acceptance criteria

- All controller flows pass end-to-end on all four platforms.
- `ux-critic` score of at least 8 out of 10 on each main screen (connect, remote view, file transfer, device list, sign-in, host approval, settings), and no accessibility blocker.
- Usability test: at least four of five participants complete a first connection without help.
- `development-judge` PASS. The lead agent signs G6.

---

## 11. Phase 7: System integration and hardening

### Objective and scope

Prove the whole system works across platforms, networks, versions and time, and fix what that reveals. No new features.

### Prerequisites

- G6 passed. Staging running the latest `main`.

### Steps

| Step | Task | Builder | Mandatory reviewers |
|---|---|---|---|
| 7.1 | Full end-to-end matrix: each host with each controller, on each link profile, direct and relayed | `qa-engineer` | `performance-analyst` |
| 7.2 | Reconnection and chaos tests: network switch, relay killed mid-session, server restart, host sleep and wake | `qa-engineer` | `security-auditor` (no unauthenticated resumption) |
| 7.3 | Compatibility and upgrade tests: previous build against current, protocol negotiation, data migration | `qa-engineer` | `architecture-reviewer` |
| 7.4 | Soak tests: 8 hour and 24 hour sessions, memory, handles, CPU drift | `qa-engineer` | `performance-analyst` |
| 7.5 | Real network tests: home broadband, mobile data, a network that blocks UDP (TURN over TLS on 443), carrier-grade NAT | `qa-engineer` with the owner | `performance-analyst` |
| 7.6 | Extended fuzzing campaign on all targets, including server message handling | `qa-engineer` | `security-auditor` |
| 7.7 | Fix everything the above finds, each fix as its own step through section 3 | Area builders | As for the area |

Skills: test campaigns (7.1 to 7.6) follow section 3.2 with `superpowers:systematic-debugging` for every failure found. Fixes (7.7) follow section 3.1.

### Testing

This phase is testing. Every failure becomes an issue with a severity and is fixed through the standard workflow.

### Code quality, security, performance, architecture

As in section 3.1 for each fix. The new performance baseline is stored after G7 sign-off (section 4.4).

### Git

Standard (section 2.10). Test campaign scripts and reports go through `docs/` and `tools/` pull requests.

### Documentation

Test reports in `docs/test-reports/`, known limitations list, gate record G7.

### Gate G7: acceptance criteria

- End-to-end matrix passes, with any exception approved by the owner and listed as a known limitation.
- Soak tests: resident memory grows by no more than 10% between hour 1 and the last hour, handle and thread counts stay flat, CPU on a static screen stays within the section 2.8 budget.
- At least 98% of session attempts across all test networks connect (directly or through a relay) within 10 seconds. The remaining attempts fail with a clear error message, never a hang.
- No open Critical or High findings.
- `/code-review ultra` run by the owner, findings fixed.
- `development-judge` PASS. The lead agent signs G7.

---

## 12. Phase 8: Security validation and compliance

### Objective and scope

Independent confirmation that the product is secure, legally sound and ready to be trusted with people's computers. No new features.

### Prerequisites

- G7 passed.
- Release candidate builds of every host and app, signed and produced by the CI pipeline from steps 4.10 and 5.9, installed against staging.

### Steps

| Step | Task | Run by | Skills | Reviewers |
|---|---|---|---|---|
| 8.1 | Threat model refresh against the built system | `security-auditor` | Section 3.2 | `crypto-reviewer`, `development-judge` |
| 8.2 | Whole-repository security review | `security-auditor`, `general-purpose` with `security-review` | Section 3.2 | `development-judge` |
| 8.3 | External penetration test and cryptographic review by an independent firm, covering apps, hosts, server, protocol, update mechanism and the release pipeline design | External specialists, coordinated by the lead agent | Section 3.2 | Owner, `security-auditor` (scope check) |
| 8.4 | Fix all external findings, then a retest by the same firm | Area builders | Section 3.1, `superpowers:receiving-code-review` | As for the area |
| 8.5 | Supply chain: software bill of materials for every artefact, reproducible build check, signing keys in a hardware module or cloud signing service, update signature verification tested end to end | `devops-engineer` | `devops-pro`, section 3.1 | `security-auditor`, `crypto-reviewer` |
| 8.6 | Licence audit and third-party notices file | `voltagent-biz:license-engineer` | Section 3.2 | `development-judge` |
| 8.7 | Privacy: data protection impact assessment under UK GDPR, privacy policy, data retention settings | `voltagent-biz:legal-advisor` drafts, lawyer approves | `legal-risk-assessment`, `humanizer` | `security-auditor` (matches what the system really stores) |
| 8.8 | Terms of service, acceptable use policy (including misuse for scams), codec licensing confirmation from the lawyer | `voltagent-biz:legal-advisor` drafts, lawyer approves | `humanizer` | Owner |
| 8.9 | Abuse response readiness: report handling, account bans, evidence retention rules | `backend-engineer`, lead agent | Section 3.1 | `security-auditor`, `voltagent-biz:legal-advisor` |

### Testing

Penetration test and retest. Every security fix adds a regression test to CI.

### Code quality and static analysis

Standard for fixes. Semgrep and CodeQL results across the whole repository reviewed in step 8.2, with no open High results.

### Security

This phase is the security validation. No open Critical or High findings from any source at the gate.

### Performance

Every fix passes the performance review in section 3.1. The full benchmark suite runs at the gate (section 4.4).

### Architecture and maintainability

`architecture-reviewer` confirms security fixes did not bypass module boundaries or ADRs.

### Documentation

Threat model v2, penetration test report and retest letter (stored as private evidence), bill of materials, third-party notices, privacy policy, terms, impact assessment, gate record G8.

### Git

Standard. Confidential reports are referenced from `docs/evidence/` and kept outside the repository.

### Gate G8: acceptance criteria

- External retest confirms every Critical and High finding fixed.
- No open Critical or High findings from any source.
- Bill of materials, licence notices and signing setup complete.
- Privacy policy, terms and impact assessment approved by a lawyer.
- `/code-review ultra` run by the owner, findings fixed.
- `development-judge` PASS. The lead agent signs G8.

---

## 13. Phase 9: Production infrastructure and release engineering

### Objective and scope

Build production, client crash reporting, the release pipeline and the operational procedures, and validate them for security and capacity. In scope: production servers and relays, telemetry, store submissions, release automation, monitoring, incident response, disaster recovery.

### Prerequisites

- G8 passed.

### Steps

| Step | Task | Builder | Skills | Mandatory reviewers |
|---|---|---|---|---|
| 9.1 | Production environment, separate from staging, defined in code: servers, relays in chosen regions, database with point-in-time recovery, secrets store | `devops-engineer` | `devops-pro`, `devops-guide` | `security-auditor`, `architecture-reviewer` |
| 9.2 | Production deployment and database migration procedure: migrations are backward compatible (expand, then contract in a later release), deploys are rolling with health checks, and every deploy has a tested rollback | `devops-engineer`, `backend-engineer` | `devops-pro` | `security-auditor`, `architecture-reviewer` |
| 9.3 | Client crash reporting and session quality telemetry: crash reports and connection metrics only, never screen content, keystrokes, clipboard or file names, with user consent where the law requires it. Updates the impact assessment and privacy policy from step 8.7, re-approved by the lawyer. | `rust-core-engineer`, `flutter-ui-engineer`, `backend-engineer` | Section 3.1 | `security-auditor`, `voltagent-biz:legal-advisor` (privacy) |
| 9.4 | Monitoring and alerting: service health, connection success rate, direct versus relayed share, time to first frame, reconnects, relay bandwidth, crash-free sessions, error rates | `devops-engineer` | `devops-pro` | `security-auditor` (privacy) |
| 9.5 | Release pipeline: build, sign, notarise, publish to update channels (beta and stable), staged rollout with a kill switch. The signing secrets for releases live in a GitHub environment of their own, which only release tags may use and which needs the owner's approval. The other rules for signing secrets in step 4.10 apply here too. | `devops-engineer` | `devops-pro` | `security-auditor`, `crypto-reviewer` (update signing) |
| 9.6 | Production security validation: dynamic scan of production endpoints (OWASP ZAP baseline), external test of production and the release pipeline by the Phase 8 firm, cloud and server configuration review | External specialists, `devops-engineer` | Section 3.2 | `security-auditor` |
| 9.7 | Relay and signalling capacity test: load production relays and signalling to twice the expected peak before launch | `qa-engineer`, `devops-engineer` | Section 3.2 | `performance-analyst` |
| 9.8 | Runbooks: incident response, signing key compromise, server compromise, relay overload, database restore, release rollback | `voltagent-biz:technical-writer`, `devops-engineer` | `humanizer` | `security-auditor` |
| 9.9 | Disaster recovery drill: restore production from backup into a clean environment, measure recovery time | `devops-engineer` with the owner | `devops-guide`, section 3.2 | `development-judge` |
| 9.10 | Rollback drill: release a build to the beta channel, roll it back, confirm clients recover | `devops-engineer`, `qa-engineer` | Section 3.2 | `development-judge` |
| 9.11 | Store listings, privacy labels, and submission of the apps for App Store and Google Play review (beta tracks first) | `voltagent-biz:content-quality-editor`, owner submits | `humanizer` | `voltagent-biz:legal-advisor` |

### Testing

- Capacity test (9.7), disaster recovery and rollback drills (9.9, 9.10).
- End-to-end smoke test of every platform against production after each deploy.
- Crash reporting tested by forcing a crash on each platform and confirming the report arrives without personal data.

### Code quality and static analysis

Standard, plus static analysis of the infrastructure definitions (for example `tflint` and Checkov if Terraform is used, `ansible-lint` if Ansible is used, `hadolint` for container files).

### Security

Steps 9.1, 9.5 and 9.6. No open Critical or High findings. Production access limited to the owner and the deployment pipeline, with two-factor authentication.

### Performance

Capacity test passes at twice expected peak. Production latency for signalling and time to first frame within budget.

### Architecture and maintainability

Production matches staging in structure, so tests on staging remain valid. `architecture-reviewer` confirms this.

### Documentation

Runbooks, deployment and migration procedure, telemetry data list for the privacy policy, gate record G9.

### Git

Standard. Production deploys only from tagged commits on `main` or `release/*` through the pipeline. No manual changes to production.

### Gate G9: acceptance criteria

- Production readiness checklist (appendix E) fully met.
- Production security validation has no open Critical or High findings.
- Capacity, disaster recovery and rollback drills passed and recorded.
- Telemetry changes covered by the updated impact assessment and privacy policy, re-approved by the lawyer.
- Apps approved for external beta testing: TestFlight external testing (which needs Apple's beta review) and a Google Play closed testing track (which goes through Play review).
- `development-judge` PASS. The lead agent signs G9.

---

## 14. Phase 10: Beta and public launch

### Objective and scope

Run a closed beta, meet exit criteria, then launch through the release gate.

### Prerequisites

- G9 passed. Beta size and recruitment plan set by the owner.

### Steps

| Step | Task | Run by | Skills | Reviewers |
|---|---|---|---|---|
| 10.1 | Closed beta release through the release gate (section 4.5): TestFlight external testing, a Google Play closed testing track, direct downloads for Windows and macOS, beta update channel | Owner, `devops-engineer` | Section 3.2 | Release gate reviewers |
| 10.2 | Feedback collection and analysis, triage into issues with severities | `voltagent-biz:ux-researcher`, `voltagent-biz:product-manager` | Section 3.2 | `development-judge` |
| 10.3 | Fixes and beta updates, each through the standard workflow and the release gate | Area builders | Section 3.1 | As for the area |
| 10.4 | Beta exit review against the criteria below | `development-judge` | Section 3.2 | Owner |
| 10.5 | Launch materials: website, store text, support pages | `voltagent-biz:content-quality-editor` | `humanizer`, `senior-frontend` for the website | `general-purpose` with `ux-critic`, `voltagent-biz:legal-advisor` |
| 10.6 | Staged public rollout through the release gate, after the owner and the lead agent have reviewed the agents' token again (ADR 0002), with monitoring watched at each stage and the kill switch ready | Owner, `devops-engineer` | Section 3.2 | `security-auditor`, `performance-analyst` |

### Testing

Beta telemetry and crash reports from step 9.3, plus a scripted regression run on every beta build.

### Code quality, security, performance and architecture

Standard for every fix. Security reports from beta users are handled under the incident runbook.

### Documentation

Beta report, known issues list, release notes for every build (`humanizer`), gate record G10.

### Git

Standard. Every beta and public build is a tagged release with a release record.

### Beta exit criteria

Initial targets, which the owner may revise in the beta plan before the beta starts:

- At least 1,000 sessions from at least 30 testers across all four controller platforms and both hosts.
- Session connection success at least 98% over the last two weeks of beta.
- Crash-free sessions at least 99.5%, measured by step 9.3 telemetry.
- No open Critical or High issues.
- Median time to first frame within budget on direct connections.
- `/code-review ultra` on the release candidate, findings fixed.

### Gate G10

`development-judge` PASS on the beta exit evidence. The owner makes the launch decision and signs G10. The public launch build then goes through the release gate.

---

## 15. Phase 11: Operations and later roadmap

### Objective and scope

Run the product safely after launch and add features without lowering quality. This phase has no end and no phase gate. Every release in it passes the release gate (section 4.5), and every feature passes the step gates.

### Prerequisites

- G10 passed.

### Recurring work

| Frequency | Task | Run by |
|---|---|---|
| Every pull request | Standard workflow, section 3 | As assigned |
| Daily | Advisory scan on `main` and released versions | CI |
| Weekly | Dependency update review, mutation tests | `devops-engineer`, `security-auditor`, scheduled with the `schedule` skill |
| Monthly | `improve` audit, metrics review, quarantined test review | Lead agent, `voltagent-biz:project-manager` |
| Quarterly | Threat model refresh, disaster recovery drill, access review | `security-auditor`, `devops-engineer` |
| Every release | Release gate, section 4.5 | As listed |
| Yearly | External penetration test | External specialists |

### Hotfix procedure

1. The incident runbook decides severity.
2. The owner creates `release/X.Y` from the released tag (section 2.10, hotfix branch procedure), and work starts on a `fix/` branch from it. A security fix is prepared privately first, as section 2.10 describes.
3. Standard workflow with the reviews for the area. Stages may run faster but none is skipped. The judge always runs.
4. Release through the release gate and the staged pipeline. Bring the fix back to `main` with a pull request that the owner merges.

### Later roadmap

Each item enters through stage B (design) as its own set of steps, and each starts with a threat model update and, for platform items, a spike: Android host, AV1 low-bandwidth mode, multi-monitor, audio, organisations and SSO, browser controller, LAN-only mode, iOS view-only host, Linux, on-premises server package.

### Testing, quality, security, performance and architecture

Standard for every change. Performance baselines are stored after each release gate. Coverage thresholds and quarantine limits apply as in section 2.7.

### Documentation

Release records, changelog, release notes, updated runbooks after every incident, and a short post-incident review for every Critical or High production incident.

### Git

Standard, including the hotfix procedure above.

### Release acceptance criteria

The release gate in section 4.5.

---

## 16. Bringing in human contributors

When contractors join:

1. Legal first: contract with confidentiality and intellectual property assignment, drafted with `voltagent-biz:legal-advisor` and approved by a lawyer.
2. Access: least privilege per area, no production or signing access, two-factor authentication required, access reviewed quarterly.
3. Onboarding: `understand-anything:understand-onboard` produces a guided tour of the codebase. They read this guide, the architecture specification and the threat model.
4. Ownership: CODEOWNERS gains their area. Pull requests in their area need their approval as well as the agent reviews and judge.
5. Human review is added as stage R0 before the agent reviews. Agent reviews and the judge stay mandatory.
6. Contractors follow the same stop rules. Merging stays as section 2.10 sets out until a second maintainer is formally appointed.

---

## 17. Appendices

### Appendix A: agent definition template

```markdown
---
name: <agent-name>
description: <one paragraph: what it does, when to use it, what it never does>
tools: <Builders: Read, Write, Edit, Grep, Glob, Bash, Skill. Reviewers: Read, Grep, Glob, Bash>
---

You are <role> for the remote desktop project.

Before starting, read docs/development-guide.md sections 1.7, 2 and 3, and the ADRs and specs
named in your task.

Responsibilities:
- <list>

Rules:
- Follow the language standards and the simplicity ladder in the guide.
- Builders: test first. Never merge. Never weaken a check, test, lint rule or gate.
  Load only the skills listed in the definition. Never run /ship, /steward, /code-review
  or update-config.
- Reviewers: never edit files, including through Bash. Never merge, approve, comment on
  or change a pull request, issue, branch or remote, and never run formatters or --fix
  modes. Build with locked dependencies. Work only in the disposable review worktree.
  Report findings with severity (Critical, High, Medium, Low, Info), file and line,
  the failure scenario, and the evidence.
- Stop and report if a security property is uncertain.

Skills you may load (builders only): <allowlist, always including
superpowers:test-driven-development and superpowers:systematic-debugging>

Output: <what the agent returns>
```

### Appendix B: step plan template headings

1. Step number and title, link to the guide step, and whether it follows section 3.1 or 3.2
2. Goal and acceptance criteria
3. Design references (spec, ADRs, threat model entries)
4. Simplicity ladder answer
5. Tasks in order, with builder agent and the failing test for each
6. Reviews required in stage H
7. Performance checks and budgets affected
8. Documentation to update
9. Risks and stop conditions specific to this step

### Appendix C: pull request template

```markdown
## Step
Guide step: N.M. Plan: docs/plans/...

## What and why

## Acceptance criteria
- [ ] ...

## Evidence
- just check: <output summary or link>
- Integration and network emulation results:
- Performance compared with baseline:

## Reviews
| Review | Reviewer | Findings | Resolution |
|---|---|---|---|

## Judge verdict
<PASS, CONDITIONAL PASS, FAIL or NOT VERIFIED> at <commit hash>, <score>/100.

<link to report>

## Security checklist
- [ ] Untrusted input validated and fuzzed where parsed
- [ ] No secrets, keys or personal data in code, logs or tests
- [ ] Permissions enforced on the host, not only on the server
- [ ] New dependencies licence-checked and reviewed

## Documentation
- [ ] Code docs  - [ ] Specs or ADRs  - [ ] Threat model  - [ ] Runbooks  - [ ] Changelog
```

### Appendix D: judge rubric

The judge scores each category from 1 (unacceptable) to 5 (excellent), citing evidence for each score.

| Category | What it checks |
|---|---|
| Correctness | Meets every acceptance criterion. Behaviour matches the spec. |
| Tests | Tests written first, cover edge cases and failures, meet thresholds, deterministic. |
| Security | Threat model mitigations in place, security reviews resolved, no unsafe shortcuts. |
| Performance | Budgets met, no unexplained regression. |
| Maintainability | Simple, consistent with ADRs and module boundaries, no dead or speculative code. |
| Documentation | Required documents updated and accurate. |
| Process | Every mandatory stage done in order, evidence attached. |

Categories that do not apply to a step (for example Performance for a documentation step) are marked N/A with a one-line reason and left out of the verdict.

Verdict rules:

- NOT VERIFIED if the evidence needed to score any applicable category is missing. Treated as a stop until the evidence is supplied.
- FAIL if any applicable category scores 1 or 2, if Correctness or Security scores below 4, or if any Critical or High finding is open.
- CONDITIONAL PASS if every applicable category scores 3 or more and Correctness and Security score 4 or more, but at least one category scores 3. The judge must list, for each category scoring 3, the specific condition that would raise it to 4. Conditions must not need new design work.
- PASS if every applicable category scores 4 or more.
- The judge states for each open Medium finding whether it agrees that it stays open. If it does not agree about one, the verdict is a CONDITIONAL PASS at best, with fixing that finding as a condition.

### Appendix E: production readiness checklist

- Monitoring and alerts for every service, tested by triggering each alert once.
- Backups automated, restore tested in the last 30 days.
- Runbooks for every alert.
- Secrets in the secrets store, rotation procedure documented and tested.
- Signing keys in a hardware module or cloud signing service, access limited to the release pipeline and the owner.
- Update rollback tested.
- Relay capacity sized for twice the expected peak, with a scaling procedure.
- Rate limits and abuse controls active.
- Privacy policy, terms and notices published.
- Incident contact route and status page in place.
- Logging contains no screen content, keystrokes, passwords, one-time codes or keys.
