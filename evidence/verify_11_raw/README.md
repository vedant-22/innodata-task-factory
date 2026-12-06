# Raw Harbor output of `make verify` (6 Dec 16:46 to 17:00)

For each of the 11 shipped tasks, the organiser's two commands ran on the shipped package path:

    harbor run -p outputs/click-8.5.1-cf19179e/tasks/<task> -a nop    -k 1 -o jobs/verify-20261206-164626/<task>/nop    --no-delete -y
    harbor run -p outputs/click-8.5.1-cf19179e/tasks/<task> -a oracle -k 1 -o jobs/verify-20261206-164626/<task>/oracle --no-delete -y

Kept here per run: Harbor's result.json, the verifier's reward.txt, the grader's report.json and the pytest output. Agent folders and large logs are left out. Absolute host paths were rewritten to repo-relative ones. The summary table is evidence/verify_11.txt.
