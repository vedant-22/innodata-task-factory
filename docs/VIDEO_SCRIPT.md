# Video script

One take, under four minutes, my screen and my voice. Every number I say is on the cue card below, which `make docs` fills from `report.json`.

## Cue card

<!-- tf:cue -->
- Tasks shipped: 11. VALID (organiser's nop 0.0 and oracle 1.0): 11. VERIFIED (every extra gate and the blind solve): 2.
- Batches: 2. Distinct phases: 6. Distinct mechanisms: 8. Interface kinds: 4.
- Funnel: 20 ideas, 12 passed screening, 11 built, 0 dropped by a gate.
- Feature tests in total: 497. Regression tests per task: 2434. Official Harbor runs: 88. Tasks also checked on amd64: 11.
- Hunk reverts killed (T1): 80 of 82. Targeted wrong implementations killed (T3): 64 of 66.
- Blind solves at reward 1.0: 10 of 11 tried.
- Grader canaries with the expected reward: 14 of 14. Cheat patches among them: 9, each scored at most the honest partial reward.
- Findings by the extra gates on tasks that already passed the official matrix: 14.
- Model cost: 145.13 USD in total, 13.19 USD per valid task, 7.3 model calls per task. API list-price equivalent reported by Claude Code. The run used a subscription.
- Replay: 11 of 11 packages byte-identical, request drift 0.
- make verify: 11 of 11 tasks give nop 0.0 and oracle 1.0.
<!-- /tf:cue -->

## Before I press record

- Terminal font 18 or larger, browser zoom a step above normal, notifications off.
- Tabs open: `README.md` on the results table, `evidence/index.html`, one task folder in the editor.
- A terminal in the repo with `make demo` typed but not run.

## Shot list

| Time | Screen | What I say |
|---|---|---|
| 0:00 | README, results table | I built a factory that turns the click repo into new coding tasks for testing and training AI agents. Coding benchmarks fail in known ways, like tests that reject correct code or answers that leak into the task. My factory checks for each failure by machine, and a planted bad case proves each check works. Then the shipped and valid counts from the cue card |
| 0:30 | Terminal, press enter on `make demo` | Model answers are replayed from my run, so you need no key. Every Docker run and both Harbor commands are live on this laptop |
| 0:45 | `evidence/index.html`, guards and canaries | How I came up with it. I started from why SWE-bench Verified had to exist and turned each failure into a gate. I rejected mining merged pull requests, because the answer is public and the feature already exists upstream |
| 1:20 | One task: `instruction.md`, then the test file with its requirement tags | Spec first. That is the core. One model session writes the patch and a separate session writes the tests, both from the spec, blind to each other. When they agree, the spec was enough |
| 2:00 | Canary table, mutation numbers, gate firings | How I checked the factory. Canaries first. Eight cheat patches score 0.0, and a hang times out. Then the T1 and T3 kill numbers from the cue card. Point at any gate that fired on a task that had already passed the official matrix |
| 2:40 | Diversity section, the task titles side by side | Variation is measured from the finished patches, not from the idea text. The most distinct five: atomic write, tuple completion, CliRunner responses, callable Choice, error handler. Say it straight: six of the eleven sit in the same area of click |
| 3:05 | Terminal, the demo has finished | These are the organiser's exact commands. Here is the result. nop 0.0, oracle 1.0, then the final table for every shipped task |
| 3:30 | Cost section | Cost per valid task from the cue card. Opus solved 10 of 11 from the instruction alone, so these are fair tasks, not hard ones. A lab can pick a model, train an agent on these environments, or point the adapter at the next click release. The repo link is in the description |

If the demo is still running at 3:05, I talk over the diversity section until it ends.

## If something breaks

- Demo fails or hangs: stop it, run `make verify` on one task instead (`make verify` prints the same nop and oracle lines), and keep talking.
- Recording breaks: record the three segments 0:00 to 1:20, 1:20 to 3:05 and 3:05 to the end, then join them with `ffmpeg -f concat -safe 0 -i parts.txt -c copy video.mp4`.
