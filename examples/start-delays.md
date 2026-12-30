# Why did a 15-second macOS job take 15 minutes?

Two public runs of the same workflow illustrate how a cancelled job can distort timing comparisons. These are development runs of [WheelScope](https://github.com/checkmate94758/wheelscope), a project under the same account. Both runs had problems. The first had a failing Windows test. In the second the Windows job passed and the macOS job never acquired a runner.

| Observation | [First run](https://github.com/checkmate94758/wheelscope/actions/runs/52754185753) | [Second run](https://github.com/checkmate94758/wheelscope/actions/runs/52754475038) |
| --- | ---: | ---: |
| macOS job creation to start | 302s | No runner recorded |
| macOS job execution interval | 15s | Unknown |
| macOS job creation to cancellation | — | 901s |
| Jobs with time included in the sum | 5 of 5 | 4 of 5 |
| Summed job time | 95s | 92s |
| Elapsed span | 315s | 901s |

The [cancelled job](https://github.com/checkmate94758/wheelscope/actions/runs/52754475038/job/163279407849) was created at 12:56:05 UTC on December 30, 2026. The REST response also recorded that instant as its start. It ended at 13:11:06. The runner ID was zero, the runner name empty and the step list empty. The GitHub check annotation independently confirmed the job had not acquired a hosted runner.

A straight sum would add 901 seconds to the other four jobs (18 + 21 + 35 + 18 seconds), for 993 seconds. The comparison keeps the 901 seconds visible, with no job duration to compare against the earlier 15 seconds. A maintainer investigating this run can check runner availability before optimizing test code.

![Stepdelta shows a 901-second elapsed span, 92 seconds of summed job time and one cancellation](start-delays.jpg)

## Repeat the comparison

From the repository root, use the saved [first run](queue-before.json) and [second run](queue-after.json). They work offline even if the links to GitHub Actions expire.

```sh
python3 -m stepdelta examples/queue-before.json examples/queue-after.json
```

These files preserve job names, timestamps and outcomes. Positive runner IDs are placeholders. We left out step details for executed jobs, so a warning about missing step details is expected. The cancelled job keeps its original `runner_id: 0` and `steps: []`. An explicitly empty list shows that GitHub recorded no steps. If you remove that field, Stepdelta lacks enough evidence to exclude the interval and the sum becomes 993 seconds.

Using the standalone download? Save [queue-before.json](https://raw.githubusercontent.com/checkmate94758/stepdelta/main/examples/queue-before.json) and [queue-after.json](https://raw.githubusercontent.com/checkmate94758/stepdelta/main/examples/queue-after.json) alongside `stepdelta.pyz` and run `python3 stepdelta.pyz queue-before.json queue-after.json`.

## Check the original runs

While GitHub retains the runs, use the following command for full step details. For the standalone download, replace `python3 -m stepdelta` with `python3 stepdelta.pyz`.

```sh
python3 -m stepdelta --public https://github.com/checkmate94758/wheelscope/actions/runs/52754185753 https://github.com/checkmate94758/wheelscope/actions/runs/52754475038
```

The [regression tests](../tests/test_start_delays.py) cover the saved example and short synthetic intervals. No rule depends on a specific runner label or a 15-minute timeout.

## What the data can show

Stepdelta reads job records. It does not request check annotations. The placeholder pattern described above must include a completed, cancelled job, a known finish and explicit empty steps. Missing runner information alone is insufficient. A job cancelled after assignment can have real execution time. A [GitHub CLI jobs export](https://github.com/cli/cli/blob/trunk/pkg/cmd/run/shared/shared.go) can omit fields needed for this distinction. Use `--public` or an [all-attempts REST export](../README.md#export-runs-with-github-cli) when possible.

Each JSON side contains the following fields.

- `start_delays` lists creation-to-start intervals where a positive runner ID, complete timing and ordered timestamps are available. These observations can include scheduling, concurrency or approval delays. The interval alone cannot establish the cause.
- `unassigned_cancellations` lists creation-to-cancellation intervals that match the placeholder pattern. Even if a later attempt succeeds, these entries remain visible.
- Both lists contain the job name, attempt number when available and seconds, sorted longest first. They exclude identified carry-overs. Human-readable reports show the longest item in each list.
- `cancelled` counts cancellations among final observed results. `failed` counts final failures, timeouts and startup failures. An earlier cancelled attempt followed by success contributes to neither count.

Time intervals across parallel jobs overlap. They cannot be added to reconstruct a wall clock or a bill. For a repository-wide view, see [GitHub Actions metrics](https://docs.github.com/en/actions/concepts/metrics).
