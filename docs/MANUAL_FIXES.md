# Manual fixes

None to any output. Every file in the shipped task packages was written by the pipeline. `make replay` rebuilds each package from the recorded model answers and compares it byte for byte with the shipped copy in `outputs/`.

One human input that is not a fix, stated here so nobody has to find it:

- `click-atomic-skip-unchanged` started from an idea I picked by hand to bring up the pipeline end to end (M1). The idea is in `tests/eval/m1_candidate.json` and is grounded in open issue 1378. It skipped ideation, screening and selection (S1 to S4). Spec, reference patch, tests, packaging and validation (S5 to S9) ran the same way as for every other task. All other tasks came out of S1 to S4.
