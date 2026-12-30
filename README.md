# Stepdelta

Find which GitHub Actions step got slower, how much time reruns consumed, and why the wall clock tells a different story from the sum of job durations.

Compare **two local JSON exports** with Python 3.10+. The comparison reads no credentials and makes no network calls. No runtime dependencies, GitHub App, or workflow changes required.

## Try it in 30 seconds

From this folder, run the bundled synthetic example.

```sh
python3 -m stepdelta examples/before.json examples/after.json
python3 -m stepdelta examples/before.json examples/after.json -f html > report.html
```

Open `report.html` in a browser or see the [sample Markdown report](examples/report.md).

| What changed in the example | Before | After | Difference |
| --- | ---: | ---: | ---: |
| Span from first job start to last finish | 64s | 120s | +56s |
| Summed job time including reruns | 138s | 205s | +67s |
| Linux tests, final attempt | 60s | 90s | +30s |
| ↳ Install dependencies | 8s | 38s | +30s |
| ↳ Run unit tests | 48s | 48s | 0s |

The first Linux attempt failed after 24 seconds. Its replacement started 6 seconds later. That replacement spent 30 extra seconds installing dependencies. The unit tests took exactly as long as before. The new 17-second docs build overlapped other work.

## Compare your runs

Use [GitHub CLI](https://cli.github.com/manual/gh_run_view) to export two runs from the same workflow. Run these commands from the Stepdelta folder. Set the repository and numeric run IDs to your own values.

```sh
repo=OWNER/REPO
before=123456
after=123457
mkdir -p exports
gh run view "$before" -R "$repo" --json jobs > exports/base.json
gh run view "$after" -R "$repo" --json jobs > exports/head.json
python3 -m stepdelta exports/base.json exports/head.json
```

For **rerun accounting**, export all attempts instead. A regular CLI export may omit attempt numbers or earlier attempts. The [workflow jobs endpoint](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run) supports `filter=all`. Use [pagination](https://cli.github.com/manual/gh_api) even for small workflows.

```sh
gh api --paginate --slurp "repos/$repo/actions/runs/$before/jobs?filter=all&per_page=100" > exports/base.json
gh api --paginate --slurp "repos/$repo/actions/runs/$after/jobs?filter=all&per_page=100" > exports/head.json
python3 -m stepdelta exports/base.json exports/head.json -f markdown
```

Only the export commands contact GitHub. You can also bring existing exports or pipe one file through stdin using `-`. Review job names, step names and run metadata before sharing anything. The HTML report is standalone and script-free.

## Output and exit codes

| Option | Effect |
| --- | --- |
| `-f text` (default) | Print jobs and steps with the largest flagged slowdowns first |
| `-f markdown` | Produce a GitHub summary suitable for a pull request |
| `-f html` | Write a portable HTML report to stdout |
| `-f json` | Export totals, earlier attempts, rows, warnings and thresholds |
| `--seconds 10 --percent 20` | Set minimum absolute and relative increases |
| `--check` | Exit 1 after producing the report if any row is flagged |

```sh
python3 -m stepdelta examples/before.json examples/after.json --check --seconds 25 --percent 50 -f json
```

This example exits **1** because the install step increased by 30s and 375%. A comparison without an alert exits **0**. Invalid inputs and options exit **2**. Without `--check`, a valid report exits **0** even if a step got slower.

Only matching rows with two successful results, available times, a positive increase and **both** thresholds met can be flagged. For a zero baseline the seconds limit alone applies to positive increases. Workflow failures appear separately. A performance check cannot replace checking the actual workflow result.

## Reading the numbers

- **Elapsed span** runs from the first timed job start to the last timed job finish, including gaps. Initial queue time is outside this window.
- **Summed job time** counts concurrent jobs separately and includes earlier attempts present in the export. Neither metric calculates billing or a dependency critical path.
- **Job and step rows** compare the last observed attempt for each job name. Keep matrix values in names. Exact names match across runs, with repeated names paired by occurrence. A rename appears as an addition and a removal. Duplicates across distinct attempts can make matching ambiguous, in which case the tool stops.
- **Reruns** count observed extra attempts of same-name jobs. Without attempt numbers or with gaps, the total is unknown. The failed count covers final job failures, timeouts and startup failures. A successful retry can hide an earlier failure in that count, so review the earlier attempts section.
- **Missing times** stay unknown. Timed totals exclude skipped and untimed jobs. Check warnings before comparing partial runs. For dependable results use finished runs with the same matrix and similar runner conditions.
- **Input** can be a JSON object containing a jobs array, a flat job array or a list of REST pages. Empty runs, mixed known run IDs within one file, short pages relative to total_count and reversed timestamps produce errors. Keep exports separate for each run.

## Development

Run `python3 -m unittest discover -s tests -v` from this directory. To install the optional command in a virtual environment, use `python3 -m pip install .` and then `stepdelta --help`. Installation may download build tools. Running from the source folder needs only Python.

Bug reports are welcome. Include a small synthetic before/after pair, Python version, expected result and actual result. Keep private workflow exports out of issues and commits.

[MIT license](LICENSE)
