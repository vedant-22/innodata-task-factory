# Technical explanation

This document follows the headings of the participant guide, in its order. After them I cover validation and limits, then how I built it. Every number about the shipped tasks lives in `outputs/<set>/report.json`. This file avoids repeating them so it cannot drift.

## 1. Design decisions

**The factory is built around the ways coding benchmarks are known to fail.** Published audits of SWE-style datasets keep finding the same defects. Tests reject correct solutions. Tests check behaviour the prompt never states. Prompts are too vague to solve. Tests are too weak to catch wrong code. The answer leaks into the prompt. The feature already exists upstream. I gave each of these one automated guard, and each guard has a planted bad case (a canary) that it must reject. Each guard also states what it cannot see.

| Failure mode | Guard | Canary it must reject | What it cannot see |
|---|---|---|---|
| Tests reject valid solutions | Tests and reference patch written from the spec in separate sessions, blind to each other (S6, S7). In batch 1 they were two different models. Blind solve from the instruction only (G13) | A test asserting a string the instruction never states (caught by G10) | A narrow test that both writers happen to share |
| Tests check unstated behaviour | Spec closure G10: every name and asserted literal the tests use (exit codes included) must appear in instruction.md | Feature test asserting an unstated literal | Unstated semantics that have no literal |
| Prompt too vague | Requirement ids traced to tests (G9). Examples in the spec run on base and on the reference (G4b) | A spec with one requirement removed leaves orphaned tests | A requirement that is stated but ambiguous to a person |
| Weak tests | Mutation testing in three tiers: hunk reverts (T1), requirement-targeted wrong implementations (T3), AST mutants (T2) | Tests with their assertions stripped | Wrong implementations nobody thought of |
| Answer leaked in the prompt | Leak gate G11: patch lines and 8-token code n-grams (string literals masked) against instruction.md and the grounding issue's code blocks | Instruction with pasted patch lines | Paraphrased leaks |
| Feature exists upstream | G2 before building (qualified names on base, three upstream heads and the full history, PR titles, one model verdict). G14 after building: 0 feature tests pass on any upstream head | `CliRunner.invoke(context_settings=...)`, which exists on upstream main | Whether a model saw a similar feature in another library |

Rule guards from the organiser's rules and my own experiments: G0 (the suite passes three times offline in the task image), G1 (feature, not a bug fix, not a risky class), G5 (patch hygiene, including click's own import rule), G6 (test hygiene), G7 (F2P and P2P agree across three repeats), G8 (the organiser's exact Harbor commands, 3+3 on arm64 and 1+1 on amd64), G15 (5+5 repeats identical) and a hardened grader with nine cheat and hang canaries.

**Spec first.** S5 writes a spec with requirement ids and a public interface. It also holds machine-checkable examples. instruction.md is rendered from it by code. The implementer (S6) never sees the tests and the test author (S7) never sees the patch. If they disagree, an arbiter routes the disagreement: to the spec when a test asserts something the spec does not state, to the patch when the spec states it and the patch does not do it, to the tests when they contradict the spec. Unstated behaviour goes back into the spec, never from the reference into the tests. That rule is what keeps the two derivations independent.

**F2P and P2P are measured, never written by a model.** S8 runs the new tests and the full existing suite on base and on the reference, three times each, inside the task image. `fail_to_pass.json` is every new test that fails on base and passes on the reference. `pass_to_pass.json` is the whole existing suite that passes at base, 2,434 node ids for click 8.5.1. The suite runs in under 3 seconds, so there was no reason to sample it.

**No existing test may change outcome.** A "change to existing behaviour" ships only behind an opt-in (a new flag or setting). Otherwise the oracle run breaks the regression rule, or the regression gets hidden from the judge.

**The verifier treats candidate code as hostile.** The first prototype could be cheated: a patch that wrote `reward.json` at import time scored 1.0 through the official oracle command. The shipped runner uses Harbor's `separate` verifier mode with only `/app/src/click` crossing over. Lists and runner files are frozen into a root-only folder before any candidate code runs. pytest runs as an unprivileged user with a clean environment and a time limit. A random sentinel test must fail. The grader runs as root with `python -I -S`, deletes any pre-existing reward file and cross-checks four channels. Eight cheat patches (reward file writes, reporter patching, sitecustomize, list rewrites, a daemon, blanket and targeted forgery, a forced exit code) all score 0.0. `make selfcheck` runs them.

**Two lanes, one source of truth.** Headline numbers come only from the Harbor lane, with the organiser's literal commands. Everything repeated (S8 states, G15 repeats, mutants) runs in a fast lane: a fresh `docker run --rm --network none` per candidate, about 4 seconds, with inputs and outputs as tar streams, so there are no bind mounts. G8 checks that both lanes give the same rewards.

**Record and replay.** Every model call goes through one layer that records the request and the answer to `cassettes/`. A later run with the same request reuses the answer. `make replay` rebuilds every shipped package from those answers with no key, recomputes every Docker result and compares the packages byte for byte with `outputs/`. Any request that changed since recording is counted as drift.

**Usage limits are not failures.** Usage limits and auth errors are infrastructure errors. So is a CLI crash. Timeouts and malformed replies count the same way. They never count as a repair attempt or a drop. The layer waits (until the reset time the CLI names, when it names one) and retries. Each call also has a wall-clock deadline, because a laptop that sleeps stops the monotonic clock that subprocess timeouts use.

**Rejected options.**
- Mining merged pull requests (the SWE-bench route). The answer is public and the feature exists upstream, which the rules forbid.
- Removing an existing feature and asking for it back. The rules say a task cannot start from a modified repository.
- Letting the model write F2P and P2P. The lists are measured instead.
- Sampling the regression suite. It is fast enough to run whole.
- `shared` verifier mode. It is simpler, but a patch can write the reward file. I proved that with the first prototype.
- A non-public network policy in task.toml. It needs Harbor's proxy sidecar with NET_ADMIN, and a host that cannot run it gives a null reward. Offline behaviour is proven in my own lane instead.

## 2. Core assumptions

- Judges run Harbor 0.25 with Docker, possibly on x86_64 and possibly without any API key. So every shipped task is checked on arm64 and amd64, and every check a judge needs runs without a key.
- pallets/click at release 8.5.1 (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) builds and passes its suite. G0 checks this in the task image on every run (three offline runs, identical outcomes).
- A feature is new if its public names do not exist at base or on any upstream head, and its feature tests fail on every upstream head (G14).
- A task is fair if a fresh model session can solve it from instruction.md alone. The blind solve is positive evidence. A failed blind solve is triaged, not hidden.
- Open issues are a good source of realistic features. Every idea cites an open issue (no maintainer refusal, no public patch) or a precedent inside click.

## 3. Reused components

- Harbor 0.25.0: the task format, the official nop and oracle runs, `harbor lint`.
- click's own test suite and pytest, inside an image built from the exact commit (base image pinned by multi-arch digest, `less` installed because 24 pager tests need it).
- The Claude Code CLI in headless mode (`claude -p`) for every model call, with a scrubbed child environment.
- Everything else in `src/` is my own code: the stages and gates, the hardened runner and grader, the fast lane, the mutators, the footprint tracer, record and replay.

## 4. Model choices

| Role | Model | Effort | Why |
|---|---|---|---|
| Ideator, spec writer, implementer, adversary | Fable 5.2 | xhigh | Idea and spec quality decide realism and variation |
| Cartographer, screener, arbiter, triage | Fable 5.2 | high | Routing and screening, cheaper |
| Test author, blind solver A | Opus 5.5 | xhigh | A different model from the implementer, so agreement is evidence |
| Blind solver B | Sonnet 5.5 | default | Difficulty signal only, never a gate. Configured but not run for this set |
| Cosmetic judge | Opus 5.5 | high | Structured verdict per task pair |

That was the plan, and the M1 task and batch 1 were built with it. On 6 Dec at 15:25 my usage limit ran out, so every role moved to Opus 5.5 at high for all calls made after that (`factory.yaml` now says so). The cassette stores which model answered each call, and replay asks for that same model, so the tasks built before the switch still rebuild byte for byte. The ledger in each run records the model of every call.

Every role is one line in `factory.yaml`, so anyone with a key can swap a model. All tools and models are listed in `docs/tools.yaml`.

## 5. Task variation strategy

The speaker's example was a "Black Friday banner" task next to a "Christmas banner" task. That pair is one mechanism with different text. I measure variation on axes that such a pair cannot satisfy.

- **Processing phase.** Where in click the change lives. There are ten phases, from tokenizing through rendering to shell completion. The phase is computed from the patch hunks through a function-to-phase map (`adapters/click/phases.yaml`).
- **Mechanism.** The kind of rule the feature adds, for example a tokenizer rule or a new extension hook. There are 13 kinds.
- **Interface kind.** New class, new kwarg, new context setting, new method, new semantics behind an opt-in. It is computed from the AST diff of the public surface.
- **Interaction surfaces.** Which other parts of click the feature must work with, for example environment variables or help output. They are mapped onto a fixed vocabulary of 12 surfaces.

Ideation runs once per phase group (five groups), each grounded in that group's code and its open issues. S3 screens the ideas. S4 then searches every subset of the screened pool and keeps a set with five distinct phases, five distinct mechanisms, at least four interface kinds and no pair sharing more than half its surfaces. Among those it picks the set with the largest minimum distance. Spares are only kept if they can replace a chosen task without breaking these rules. Labels are derived again from the finished patch and tests (G16), so a mislabelled idea shows up.

The headline proof is the execution footprint: the set of click functions each task's feature tests execute on the reference. Two tasks with the same machinery overlap a lot. The banner pair is the control, and every shipped pair sits below it (max 0.775 against 1.0). That bar is low. 21 of 55 pairs share more than half their footprint, and six of eleven tasks derive to the same phase, so the evidence page marks the set-level check as not passed. The most distinct five (README) share at most 46%.

What actually happened in batch 2: it used a different seed but drew from the idea pool batch 1 had screened, minus the ideas already built. S4 could not find a fully distinct set in what was left, so batch 2 repeats a phase and a mechanism, and the report shows those label violations per batch.

## 6. Validation

See `outputs/<set>/evidence/` per task: the Harbor job results and grader reports for every official run, the S8 state runs, the S10 gate results, and the blind solve. `make verify` re-runs the official commands. `make replay` regenerates the packages. `make selfcheck` runs every canary.

## 7. Manual fixes

See `docs/MANUAL_FIXES.md`. No output was edited by hand.

## 8. Limitations

- With eleven tasks I show per-task evidence. I do not claim dataset-level statistics.
- T2 (AST mutants) ran only on the first task. The batch tasks have T1 and T3.
- In-process forgery of test results cannot be fully excluded when candidate code runs in the same interpreter as pytest. The runner raises the cost and reports tripwire hits.
- G10 and G11 are lexical. They catch unstated strings and pasted code, not paraphrase. G11 also fires on 7 shipped tasks. I checked the worst one (help page): the shared lines are the usage example and the public method names the instruction must state, not implementation logic. I ship those tasks as VALID, not VERIFIED, and did not loosen the gate.
- Gate canaries (`make selfcheck-gates`) cover G2, G9, G10 and G11. T1, T3 and G13 are shown working on real candidates (their firings are in the report) rather than on planted inputs.
- The tasks are fair rather than hard: the blind solver scored 1.0 on 10 of 11. The weaker second solver that would measure difficulty is configured but was not run.
- The G4 file-hint rule also fires on user-side callbacks written inside a requirement (`def cb(...)`). It costs a repair call. I left it frozen during the batch so replay stays exact.
- After the switch, the implementer and the test author of the later batch 2 calls are the same model. Their independence then rests only on the split of inputs: each sees the spec and never the other's output.
- I never say "contamination-free". G2 and G14 show the feature is not upstream. They cannot show that no model has seen something similar elsewhere.

## 9. How we built this

My teammate and I spent the first days just reading. We went through the problem statement and the Harbor docs, and we read about why SWE-bench Verified had to be cleaned up by hand. That reading turned into the list of failure modes in section 1. We sketched the stages on paper, argued about which checks were worth building, and picked click because its test suite is fast enough to run in full every time.

We used Claude Code (Opus 5.5, with Fable 5.2 for some planning) to write most of the code from our design, one stage at a time. We read what it wrote, ran it, and sent it back when it was wrong. Several design changes came from things that broke in practice, and section 8 lists what is still weak. Every model the pipeline itself calls is listed in section 4 and in `docs/tools.yaml`.
