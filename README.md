# Stepdelta

**Why did my GitHub Actions workflow slow down?** Compare two runs to find slower jobs and steps, distinguish a long wait for a runner from slower execution and avoid counting successful jobs twice after a partial rerun.

Use two public run URLs or two local JSON exports. Stepdelta requires Python 3.10 or newer and has no runtime dependencies.

## Try a real example offline

One macOS job waited **901 seconds** before cancellation. The four jobs that ran took **92 seconds** combined. [See the report](examples/start-delays.md) or reproduce the job totals from the saved timings.

[Download the source ZIP](https://github.com/checkmate94758/stepdelta/archive/refs/heads/main.zip), unzip it and open a terminal in the folder containing this README. On Windows use `py` in place of `python3`.

```sh
python3 -m stepdelta examples/queue-before.json examples/queue-after.json
```

No installation or login is needed. The small files keep the job timings and omit individual steps. For a step-by-step comparison, try the [rerun example](#try-the-offline-example-from-source).

[Report an unexpected result or setup problem](https://github.com/checkmate94758/stepdelta/issues/new?template=report.md) with public run links or a small synthetic example. Keep private exports and logs off GitHub.

## Compare two public runs

[Download stepdelta.pyz](https://github.com/checkmate94758/stepdelta/releases/download/v0.2.1/stepdelta.pyz) or [check the release and checksums](https://github.com/checkmate94758/stepdelta/releases/tag/v0.2.1). If you already have the source, replace `python3 stepdelta.pyz` with `python3 -m stepdelta`.

Copy two **run overview** links for the same workflow in the same public repository. Put the baseline first. This example compares an [earlier test run](https://github.com/checkmate94758/stepdelta/actions/runs/52750816415) with the [next run](https://github.com/checkmate94758/stepdelta/actions/runs/52751061054) while both are available.

```sh
python3 stepdelta.pyz --public https://github.com/checkmate94758/stepdelta/actions/runs/52750816415 https://github.com/checkmate94758/stepdelta/actions/runs/52751061054 -f html > report.html
```

Open `report.html` locally. For those two original runs the elapsed span was 23 seconds both times. Summed job time changed from 47 to 49 seconds. Drop `-f html > report.html` to read the result in your terminal.

Only `--public` contacts GitHub. It sends the two public repository and run identifiers to `api.github.com`, without credentials. It reads [workflow metadata](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run) and [all pages of job timings](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run). No logs or artifacts are downloaded. Supply completed runs with URLs that end in `/actions/runs/ID`. Job links, attempt links, query strings and redirects are rejected.

Public comparisons require at least four requests. [GitHub’s anonymous limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) apply across a shared IP address. The client limits each run to 2,500 job records, each response to 8 MiB and both runs to 32 MiB combined. For rate limits, expired runs or private projects, use existing local exports.

## Was the job slow or waiting to start?

In the [offline example](examples/start-delays.md), the first macOS job took 302 seconds to start and 15 seconds to run. Its replacement never got a runner. Adding up every timestamp pair would give 993 job-seconds. Stepdelta counts the cancelled interval toward the elapsed span only.

Use `--public` or the REST export below for start delays. The report shows the longest observed creation-to-start gap for each run. Scheduling, approvals and other workflow rules can contribute. These gaps do not trigger `--check`.

## Compare two local files offline

```sh
python3 stepdelta.pyz before.json after.json
```

Without `--public`, Stepdelta reads local exports and makes no network calls. For a quick synthetic example, download [before.json](https://raw.githubusercontent.com/checkmate94758/stepdelta/v0.2.1/examples/before.json) and [after.json](https://raw.githubusercontent.com/checkmate94758/stepdelta/v0.2.1/examples/after.json) or follow the source instructions below.

## Try the offline example from source

Use the same folder as the offline example above. If you prefer Git, clone the repository once.

```sh
git clone https://github.com/checkmate94758/stepdelta.git
cd stepdelta
```

Run the bundled synthetic example offline.

```sh
python3 -m stepdelta examples/before.json examples/after.json
python3 -m stepdelta examples/before.json examples/after.json -f html > report.html
```

Open `report.html` in a browser or see the [sample Markdown report](examples/report.md).

| What changed in the example | Before | After | Difference |
| --- | ---: | ---: | ---: |
| Span from first job start to last finish | 64s | 159s | +95s |
| Summed job time including reruns | 138s | 205s | +67s |
| Linux tests, final attempt | 60s | 90s | +30s |
| ↳ Install dependencies | 8s | 38s | +30s |
| ↳ Run unit tests | 48s | 48s | 0s |

The Linux job failed after 24 seconds. Its retry began 6 seconds after the last job of the first attempt finished. Installing dependencies took 30 extra seconds. The unit tests took exactly as long as before.

**Why do eight records count as five jobs?** The second attempt lists three successful jobs again with new IDs but their original timestamps. Adding all eight records gives 296 job-seconds. Stepdelta excludes the 91 seconds already counted for lint, macOS and docs, leaving 205 job-seconds and one actual retry.

## Export runs with GitHub CLI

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

For **rerun accounting and start delays**, export all attempts instead. A regular CLI export may omit attempt numbers, earlier attempts, job creation times and runner IDs. The [workflow jobs endpoint](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run) supports `filter=all`. Use [pagination](https://cli.github.com/manual/gh_api) even for small workflows.

```sh
gh api --paginate --slurp "repos/$repo/actions/runs/$before/jobs?filter=all&per_page=100" > exports/base.json
gh api --paginate --slurp "repos/$repo/actions/runs/$after/jobs?filter=all&per_page=100" > exports/head.json
python3 -m stepdelta exports/base.json exports/head.json -f markdown
```

In this offline workflow only the export commands contact GitHub. You can also bring existing exports or pipe one file through stdin using `-`. Review job names, step names and run metadata before sharing anything. The HTML report is standalone and script-free.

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

Only unambiguous matches with two successful results, available times, a positive increase and **both** thresholds met can be flagged. For a zero baseline the seconds limit alone applies to positive increases. Workflow failures appear separately. A performance check cannot replace checking the actual workflow result. Large matrices can exceed GitHub’s job summary size limit. Save an HTML or JSON report in that case.

## Reading the numbers

- **Elapsed span** runs from the earliest recorded job start to the last recorded finish among timed jobs and unassigned cancellations. It includes gaps. It excludes any time before the earliest such start.
- **Summed job time** counts concurrent jobs separately and includes earlier attempts present in the export. The two metrics do not calculate billing or a dependency critical path.
- **Cancellations** are counted separately from final failures. A completed cancellation with runner ID zero, no runner name, an explicitly empty step list, identical creation and start times and a known finish has no recorded execution. Stepdelta excludes its duration from summed job time and job comparisons. If the evidence is incomplete it preserves the reported times. [Details and JSON fields](examples/start-delays.md#what-the-data-can-show).
- **Job and step rows** compare the last observed execution for each job name. Keep matrix values in names. A rename appears as an addition and a removal. Repeated names are shown in input order, marked uncertain and excluded from alerts. This also applies to steps under a repeated job name. If duplicate names still prevent matching across attempts, the tool stops.
- **Reruns** count extra non-skipped attempts of same-name jobs after excluding carried-over records. Without attempt numbers, with gaps or with uncertain timing evidence, the count is unknown. The failed count covers final job failures, timeouts and startup failures. Check earlier attempts for failures hidden by a successful retry.
- **Missing times** stay unknown. Timed totals exclude skipped and untimed jobs. Check warnings before comparing partial runs. For dependable results use finished runs with the same matrix and similar runner conditions.
- **Input** can be a JSON object containing a jobs array, a flat job array or a list of REST pages. Empty runs, mixed known run IDs within one file, duplicate job IDs, missing pages relative to `total_count` and reversed timestamps produce errors. Keep exports separate for each run.

### How partial reruns are counted

[GitHub can keep earlier outputs when only some jobs run again](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs). A later attempt can list an earlier result under a new job ID.

Stepdelta infers a carry-over only within the same run, across distinct attempts and job IDs. It requires the same name, positive runner ID, start, finish, completed outcome and parsed steps. The original record must exist by the start time and each later record must be created **after** that same finish time. These checks use the exported metadata and cannot verify runner activity independently.

If times repeat across attempts or a job appears to start before its record was created but the evidence is incomplete, Stepdelta keeps the times and warns that the sum may be high. The affected rows cannot trigger `--check`. A repeated job ID instead signals an invalid export. Fetch all pages again.

In JSON, `records` counts input rows. `carried_over` and `carried_seconds` describe the excluded records. `jobs`, `timed` and `job_seconds` describe the remaining records. Each comparison row includes an `ambiguous` flag.

## Development

Run `python3 -m unittest discover -s tests -v` from this directory. To install the optional command in a virtual environment, use `python3 -m pip install .` and then `stepdelta --help`. Installation may download build tools. Running from the source folder needs only Python.

[Release notes and maintenance](CHANGELOG.md) · [MIT license](LICENSE)
