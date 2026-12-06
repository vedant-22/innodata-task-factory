# Video script

One take, under four minutes, my screen and my voice. Every number I say is on the cue card below, which `make docs` fills from `report.json`.

## Cue card

<!-- tf:cue -->
<!-- /tf:cue -->

## Before I press record

- Terminal font 18 or larger, browser zoom 125%, notifications off.
- Tabs open: `README.md` on the results table, `evidence/index.html`, one task folder in the editor.
- A terminal in the repo with `make demo` typed but not run.

## Shot list

| Time | Screen | What I say |
|---|---|---|
| 0:00 | README, results table | I built a factory that turns the click repo into new coding tasks for testing and training AI agents. Coding benchmarks fail in known ways, like tests that reject correct code or answers that leak into the task. My factory checks for each failure by machine, and a planted bad case proves each check works. Then the shipped and valid counts from the cue card |
| 0:30 | Terminal, press enter on `make demo` | Model answers are replayed from my run, so you need no key. Every Docker run and both Harbor commands are live on this laptop |
| 0:45 | `evidence/index.html`, guards and canaries | How I came up with it. I started from why SWE-bench Verified had to exist and turned each failure into a gate. I rejected mining merged pull requests, because the answer is public and the feature already exists upstream |
| 1:20 | One task: `instruction.md`, then the test file with its requirement tags | Spec first. That is the core. One model writes the patch and a different model writes the tests, both from the spec, blind to each other. When they agree, the spec was enough |
| 2:00 | Canary table, mutation numbers, gate firings | How I checked the factory. Canaries first. Nine cheat patches score 0.0. Then the T1 and T3 kill numbers from the cue card. Point at any gate that fired on a task that had already passed the official matrix |
| 2:40 | Diversity section, the task titles side by side | Variation is measured from the finished patches, not from the idea text. Distinct phases and mechanisms from the cue card |
| 3:05 | Terminal, the demo has finished | These are the organiser's exact commands. Here is the result. nop 0.0, oracle 1.0, then the final table for every shipped task |
| 3:30 | Cost section | Cost per valid task from the cue card. A lab can pick a model, train an agent on these environments, or point the adapter at the next click release. The repo link is in the description |

If the demo is still running at 3:05, I talk over the diversity section until it ends.

## If something breaks

- Demo fails or hangs: stop it, run `make verify` on one task instead (`make verify` prints the same nop and oracle lines), and keep talking.
- Recording breaks: record the three segments 0:00 to 1:20, 1:20 to 3:05 and 3:05 to the end, then join them with `ffmpeg -f concat -safe 0 -i parts.txt -c copy video.mp4`.
