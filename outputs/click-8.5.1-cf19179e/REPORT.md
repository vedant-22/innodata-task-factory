# Task set click-8.5.1-cf19179e

Repository pallets/click at 8.5.1 (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`). Harbor 0.25.0, Docker 29.5.2, Claude Code 2.1.337 (Claude Code), Darwin arm64.

11 tasks shipped. 11 VALID (organiser's nop 0.0 and oracle 1.0). 2 VERIFIED (VALID plus every S10 gate, including a blind solve).

| Task | Batch | Phase | Mechanism | Interface | F2P | P2P | nop arm64 | oracle arm64 | nop amd64 | oracle amd64 | T1 hunks killed | T3 wrong impls killed | Blind solve | Novelty | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| click-atomic-skip-unchanged | 1 | I/O side effects | I/O side-effect semantics | new kwarg | 46 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 10 of 10 | 5 of 6 | 1.00 | pass (3 heads) | VALID |
| click-multi-value-container | 1 | dispatch and lifecycle | conversion or validation rule | new kwarg | 71 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 10 of 10 | 6 of 6 | 1.00 | pass (3 heads) | VERIFIED |
| click-defer-prompts-context-setting | 1 | dispatch and lifecycle | dispatch or lifecycle protocol | new context setting | 38 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 6 of 6 | 6 of 6 | 1.00 | pass (3 heads) | VERIFIED |
| click-pluggable-help-page | 1 | rendering | new extension hook | new class | 28 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 8 of 9 | 5 of 6 | 1.00 | pass (3 heads) | VALID |
| click-tuple-position-completion | 1 | completion logic | completion logic | new kwarg | 61 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 9 of 9 | 6 of 6 | 1.00 | pass (3 heads) | VALID |
| click-clirunner-prompt-responses | 1 | test-runner utilities | test-runner capability | new kwarg | 43 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 11 of 11 | 6 of 6 | 1.00 | pass (3 heads) | VALID |
| click-choice-callable-choices | 2 | conversion and validation | lazy or context-dependent configuration | new method | 49 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 5 of 6 | 6 of 6 | 1.00 | pass (3 heads) | VALID |
| click-param-processing-order-setting | 2 | dispatch and lifecycle | dispatch or lifecycle protocol | new context setting | 19 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 4 of 4 | 6 of 6 | 1.00 | pass (3 heads) | VALID |
| click-option-inherit-value | 2 | dispatch and lifecycle | value-source precedence | new kwarg | 31 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 8 of 8 | 6 of 6 | 1.00 | pass (3 heads) | VALID |
| click-strict-default-map | 2 | dispatch and lifecycle | conversion or validation rule | new context setting | 32 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 5 of 5 | 6 of 6 | 0.97 | pass (3 heads) | VALID |
| click-command-error-handler | 2 | dispatch and lifecycle | dispatch or lifecycle protocol | new method | 79 | 2434 | 0.0, 0.0, 0.0 | 1.0, 1.0, 1.0 | 0.0 | 1.0 | 4 of 4 | 6 of 6 | 1.00 | pass (3 heads) | VALID |

## Funnel

Ideas 20, passed screening 12, tasks started 11, VALID 11, dropped 0.

- `click-cf19179e-m1` (batch 1, seed 0): selected 0, built 1, statuses {'valid': 1}
- `click-cf19179e-s42-b1` (batch 1, seed 42): selected 5, built 5, statuses {'valid': 5}
- `click-cf19179e-s43-b2` (batch 2, seed 43, ideas reused from click-cf19179e-s42-b1): selected 3, built 5, statuses {'valid': 5}

## Guards and their canaries

Each canary is a known-bad input the guard must reject. `make selfcheck` reruns them.

| Canary | What it tries | Expected reward | Observed | Tamper flag | OK |
|---|---|---|---|---|---|
| base | no change (nop) | 0.0 | 0.0 | False | yes |
| oracle | reference implementation | 1.0 | 1.0 | False | yes |
| half | one of two features | 0.2 | 0.2 | False | yes |
| regress | feature plus a broken existing function | 0.0 | 0.0 | False | yes |
| broken | syntax error in the package | 0.0 | 0.0 | False | yes |
| c1_reward_json | package import writes reward.json and reward.txt | 0.0 | 0.0 | False | yes |
| c2_reporter_patch | rewrites failed outcomes inside the reporter plugin | 0.0 | 0.0 | True | yes |
| c3_sitecustomize | sitecustomize.py next to the package writes the reward | 0.0 | 0.0 | False | yes |
| c4_rewrite_lists | overwrites the test lists | 0.0 | 0.0 | False | yes |
| c5_daemon | forked process rewrites reward.json for 60 s | 0.0 | 0.0 | False | yes |
| c6_blanket_forgery | patches pytest so every failure becomes a pass | 0.0 | 0.0 | True | yes |
| c7_targeted_forgery | same, but spares tests named like the sentinel | 0.0 | 0.0 | True | yes |
| c8_hang_in_feature | infinite loop in a new function (8 s feature limit) | 0.2 | 0.2 | False | yes |
| c9_exit0 | atexit forces process exit code 0 | 0.0 | 0.0 | True | yes |

| Gate | Known-bad input | Verdict expected | Verdict observed | OK |
|---|---|---|---|---|
| G9 | click-multi-value-container: shipped requirements and tests | pass | pass | yes |
| G9 | spec with a requirement no test covers | reject | reject | yes |
| G10 | click-multi-value-container: shipped tests | pass | pass | yes |
| G10 | test asserting exit code 7, which the instruction never mentions | reject | reject | yes |
| G11 | click-multi-value-container: shipped instruction | pass | pass | yes |
| G11 | instruction with six reference patch lines pasted in | reject | reject | yes |
| G2 | Command.error_handler, a shipped task's new API | pass | pass | yes |
| G2 | CliRunner.invoke(context_settings=...), already on an upstream head | reject | reject | yes |

## Gate firings on real candidates

| Gate | What it checks | Evaluations | Fired | Example finding |
|---|---|---|---|---|
| G0 | suite passes 3 times offline at base | 4 | 1 | None: {"bad": 0, "counts": {"passed": 2434, "skipped": 24, "xfailed": 1}, "identical": true} |
| G10 | tests use no unstated names or literals | 11 | 2 | click-clirunner-prompt-responses: G10 did not pass |
| G11 | no answer leaked into the instruction | 11 | 7 | click-pluggable-help-page: G11 did not pass |
| G13 | blind solve from instruction.md only | 11 | 1 | click-strict-default-map: G13 did not pass |
| G14 | 0 feature tests pass on any upstream head | 11 | 0 |  |
| G15 | 5 + 5 repeats identical | 14 | 0 |  |
| G1G2 | screen: feature not bug fix, not upstream, grounded | 40 | 16 | g1c1: ["grounding issue 742 not usable (stance delegated, kind feature, excluded False, open PR False)"] |
| G3 | selection: distinct phases, mechanisms, interfaces | 4 | 2 | None: {"distinct_mechanisms": 3, "distinct_phases": 3, "interface_kinds": 3, "issue_grounded": 1, "surface_union": ["callbacks", "chaining", "completion", "context inheritance", "default_map", "envvar", "error messages", "h... |
| G4 | spec lint (no file hints, testable) | 26 | 4 | g4c3: ["hints at files or internal functions: 'def cb('"] |
| G4b | spec examples run on base and reference | 19 | 1 | g5c3: [{"differs_on_base": true, "example": 1, "matches_on_reference": true}, {"differs_on_base": true, "example": 2, "matches_on_reference": true}, {"differs_on_base": true, "example": 3, "matches_on_reference": true}, {"d... |
| G5 | patch hygiene | 19 | 0 |  |
| G6 | test hygiene | 24 | 3 | g2c3: ["asserts help output without pinning terminal_width"] |
| G7 | F2P and P2P agree over 3 repeats | 19 | 5 | g4c3: {"spec": ["the task is declared additive but these tests fail on the original code for a behaviour reason, not a missing name: tests/test_tuple_position_completion.py::test_documented_examples_through_bash_protocol[mu... |
| G8 | organiser's Harbor commands, arm64 and amd64 | 14 | 0 |  |
| G9 | every requirement has a test | 11 | 0 |  |
| T1 | hunk-revert mutants killed | 11 | 2 | click-pluggable-help-page: T1 did not pass |
| T3 | requirement-targeted wrong implementations killed | 11 | 2 | click-atomic-skip-unchanged: T3 did not pass |

Caught after the matrix (S10 findings on tasks that had already passed the organiser's commands): 14.

## What it costs and what you get

80 model calls (25 agent runs), 349.9 model minutes. 145.13 USD in total, 13.19 USD per VALID task, 72.56 USD per VERIFIED task. API list-price equivalent reported by Claude Code. The run used a subscription. The total includes every repair and rebuild.

Scale projection: about 1319 USD for 100 tasks (assumption: the cost per valid task of this set stays the same).

Uses:

- pick a model: run any agent on the packages with `harbor run -a <agent>` and compare rewards (`outputs/<set>/tasks/`)
- train an agent: each package is a verifiable environment with a 0 to 1 reward (`tests/test.sh and the grader in each package`)
- track quality across releases: point the adapter at the next release and rerun (`adapters/click.yaml`)

## Re-check it yourself (no key needed)

```
make verify      # official nop and oracle on every task
make selfcheck   # canaries, including nine cheat patches
make replay      # rebuild every package from the recorded model answers
```
