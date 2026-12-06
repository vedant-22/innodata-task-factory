# Coding Task Factory for pallets/click

I built a pipeline that reads a local clone of pallets/click at release 8.5.1 (commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) and turns it into new feature tasks in the Harbor 0.25 format. Each task has a requirement document, a reference patch, feature tests, the full regression list and a Dockerfile pinned to that commit. A task ships only after the organiser's two Harbor commands give 0.0 without the patch and 1.0 with it. Nothing is fixed by hand.

This README is short for now. The full one, with the results table and the numbers, is generated from `outputs/<set>/report.json` by `make docs`.

## Verify the shipped tasks (no API key needed)

You need Docker, git, [uv](https://docs.astral.sh/uv/) and Harbor 0.25. The organiser's install line works:

```bash
pip install "harbor==0.25.*"
```

Then run these three:

```bash
make setup     # python env, clone of click at the base commit, doctor check
make verify    # official harbor nop and oracle on every shipped task
make replay    # rebuild every shipped package from the recorded model answers and compare byte for byte
```

`make verify` runs exactly these two commands per task and fails on any reward other than 0.0 and 1.0:

```bash
harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y
harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y
```

## Where things are

| Path | What it holds |
|---|---|
| `outputs/click-8.5.1-cf19179e/tasks/` | The task packages. Each folder has only the five Harbor parts |
| `outputs/click-8.5.1-cf19179e/evidence/` | Per task: spec, build record, the Harbor job results and logs |
| `src/taskfactory/` | The pipeline. Stages S0 to S10, gates, the hardened test runner, the model layer |
| `adapters/click.yaml` | Everything that is specific to click. The code reads it and names no repository |
| `cassettes/` | Every model answer the pipeline used, so a run can be replayed without a key |
| `factory.yaml` | Which model does which job |
| `docs/MANUAL_FIXES.md` | Hand edits to outputs (there are none) |

## Run the pipeline yourself

This part needs a model. A Claude Code login works, and so does `ANTHROPIC_API_KEY` in the environment.

```bash
make run       # batch 1: five tasks, seed 42
```

Model calls are recorded the first time and reused after that. So an interrupted run resumes where it stopped. No answer is paid for twice.
