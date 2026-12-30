# Stepdelta releases

## 0.2.1

- Fix inflated job time for completed cancellations with no recorded runner or steps and a placeholder start equal to creation. Preserve their elapsed interval and display final cancellations separately.
- Report the longest observed creation-to-start delay and include the per-attempt intervals in JSON. Keep scheduling delays out of execution alerts. See [the real comparison](examples/start-delays.md).

## 0.2.0

- Compare two completed public run URLs with an explicit `--public` option. The existing local JSON workflow stays offline.
- Download a single `stepdelta.pyz` file and run it directly with Python. No package installation needed.
- Handle UTF-8 input and output on legacy consoles, distinguish nested job and step names and keep markup literal in reports.
- Return `2` on incomplete output, including when the receiving process has already closed a pipe. Keep local paths and unrecognized argument values out of command errors.

## 0.1.1

- Exclude carried-over results only when the timing and execution evidence agree. Keep uncertain records visible without firing slowdown alerts.
- Reject repeated job IDs and incomplete paginated exports. Keep repeated names distinct and exclude ambiguous pairs from alerts.

## 0.1.0

Initial offline comparison of GitHub Actions job exports.

## Maintenance

Use synthetic data for regression tests. Run `python3 -m unittest discover -s tests -v` and compare the bundled example with `examples/report.md`. The CLI and standalone application are exercised in CI. The public-mode tests use simulated HTTP responses, so normal CI needs neither GitHub API access nor secrets.

For a release, update the project and package versions, release links and these notes. From a clean checkout run `python3 -m build` in an environment with the build frontend installed, then `python3 -I -S scripts/build_zipapp.py dist/stepdelta.pyz`. Install the wheel in a separate environment. Run the examples through both entry points, compare a pair of public runs against a local export, and review the files for private data. Attach only the verified wheel, standalone program and SHA-256 checksums to the tested tag.

Keep an eye on the [GitHub job API](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run), API version and how carried-over jobs appear. Check API or inference changes against known partial reruns. Identical names without reliable run and attempt metadata may still be impossible to pair.
