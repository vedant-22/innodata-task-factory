# Coding Task Factory for pallets/click

Task Factory turns a clean clone of pallets/click 8.5.1 into new feature tasks in Harbor format, and checks each one by machine before it ships.

I built it because coding benchmarks fail in known ways. Tests reject correct code. Tests check things the prompt never says. The answer leaks into the prompt. The feature already exists upstream. My factory has one automated guard for each of these, and each guard has a planted bad case (a canary) that proves it can fail. A lab can use the tasks to pick a coding model, to train an agent on verifiable environments, or to rerun the same factory on the next click release.

Base: pallets/click at release 8.5.1, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`. Nothing in `outputs/` was edited by hand (`docs/MANUAL_FIXES.md`).

## Results

<!-- tf:headline -->
<!-- /tf:headline -->

<!-- tf:results -->
<!-- /tf:results -->

nop and oracle are the organiser's two Harbor commands, three runs each on arm64 (one more of each on amd64 is in the evidence). T1 reverts each hunk of the reference patch. T3 asks a model for plausible wrong implementations, each one aimed at a single requirement. The blind solve gives a fresh model session only `instruction.md`. VALID means the organiser's matrix passes. VERIFIED also needs every extra gate and the blind solve.

The full report with every gate and canary is `outputs/click-8.5.1-cf19179e/evidence/index.html` (one static file, open it in a browser). The same numbers are in `report.json` next to it.

## Where each judging criterion is proved

| Criterion | Where to look |
|---|---|
| Working implementation and repeatability | `make verify` (official commands, no key), `make replay` (rebuilds every package from recorded answers and compares byte for byte), two batches with different seeds in `cassettes/` |
| Validity and validation evidence | `outputs/<set>/evidence/<task>/`: Harbor job results, S8 state runs, mutation results, blind solve. `make selfcheck` runs the cheat canaries |
| Meaningful task variation | `outputs/<set>/diversity.json` and the variation section of `evidence/index.html`. The labels are derived from each finished patch, not declared |
| Originality and engineering judgment | `docs/TECHNICAL.md` sections 1 and 5, `ops/DECISIONS.md` |
| Practical impact and communication | The cost and funnel section of `evidence/index.html`, `docs/TECHNICAL.md` |

## Verify the shipped tasks (no API key needed)

You need Docker, git, [uv](https://docs.astral.sh/uv/) and Harbor 0.25. The organiser's install line works:

```bash
pip install "harbor==0.25.*"
```

Then:

```bash
make setup     # python env, clone of click at the base commit, doctor check
make verify    # official harbor nop and oracle on every shipped task
make replay    # rebuild every shipped package from the recorded model answers, compare byte for byte
make demo      # the factory end to end in under three minutes (answers replayed, Docker and Harbor live)
```

`make verify` runs exactly these two commands per task and fails on any reward other than 0.0 and 1.0:

```bash
harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y
harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y
```

## How it works

1. **S0 ingest.** Build a task image at the base commit. The whole click suite must pass three times offline (G0).
2. **S1 to S4 discovery.** Map click into processing phases, generate ideas per phase from the code and its open issues, screen them (feature, not a bug fix, not already upstream), then pick a batch of ideas with distinct planned phases and mechanisms. The labels are derived again from each finished patch, and the report shows the derived ones.
3. **S5 spec.** One model writes a spec with numbered requirements and runnable examples. `instruction.md` is rendered from it by code.
4. **S6 and S7.** One model session writes the patch from the spec. Another writes the tests from the spec. Neither sees the other's work. In batch 1 these were two different models (docs/TECHNICAL.md section 4). An arbiter decides which side of a disagreement has to change.
5. **S8 assemble.** F2P and P2P are measured by running the tests three times on base and on the reference, never written by a model.
6. **S9 matrix.** The organiser's two Harbor commands, plus 5 + 5 repeats in a fast lane that must give the same rewards.
7. **S10 harden.** Requirement tracing, hunk-revert and targeted mutants, a blind solve, spec closure and leak checks. A novelty check runs the feature tests on three upstream heads.

The grader runs Harbor's `separate` verifier mode. Only `/app/src/click` crosses from the agent container. Nine cheat patches (reward file writes, reporter patching, a daemon, forged results and more) all score 0.0.

## Where things are

| Path | What it holds |
|---|---|
| `outputs/click-8.5.1-cf19179e/tasks/` | The task packages. Each folder has only the Harbor parts |
| `outputs/click-8.5.1-cf19179e/evidence/` | Per task: spec, build record, Harbor job results and logs, S10 results |
| `src/taskfactory/` | The pipeline: stages, gates, the hardened runner and grader, the model layer |
| `adapters/click.yaml` | Everything specific to click. The rest of the code names no repository (a test checks this) |
| `cassettes/` | Every model answer the pipeline used, so a run replays without a key |
| `factory.yaml` | Which model does which job |
| `docs/TECHNICAL.md` | Design decisions, assumptions, reused parts, model choices, variation strategy, limits |
| `docs/tools.yaml` | Every tool and model used |
| `docs/MANUAL_FIXES.md` | Hand edits to outputs (there are none) |

## Run the pipeline yourself

This part needs a model. A Claude Code login works, and so does `ANTHROPIC_API_KEY` in the environment.

```bash
make run       # batch 1: five tasks, seed 42
```

Model calls are recorded the first time and reused after that. So an interrupted run resumes where it stopped, and no answer is paid for twice. To point the factory at another repository, write a new file under `adapters/`.
