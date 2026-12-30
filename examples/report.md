## Stepdelta

- Baseline  64s span | 138s job time | 3/3 timed | 0 reruns | 0 failed jobs
- Current   159s span | 205s job time | 5/5 timed | 1 rerun | 0 failed jobs
- Slowdowns require 10s and 20% on unambiguous successful pairs
- Current · 7s from creation to start (longest of 5) · Docs · attempt 1
- Start delays may include scheduling or approvals. They never trigger slowdown alerts.
- Current · Test (Linux) · earlier attempt 1 used 24s (failure → success)

| Job | Before | After | Change | Result |
| --- | ---: | ---: | ---: | --- |
| Test (Linux) | 60s | 90s | +30s | success &#91;slow&#93; |
| Test (macOS) | 62s | 61s | -1s | success |
| Lint | 16s | 13s | -3s | success |
| Docs | — | 17s | — | added (success) |

| Step | Before | After | Change | Result |
| --- | ---: | ---: | ---: | --- |
| Test (Linux) / Install | 8s | 38s | +30s | success &#91;slow&#93; |
| Lint / Checkout | 4s | 4s | 0s | success |
| Test (Linux) / Checkout | 4s | 4s | 0s | success |
| Test (Linux) / Unit tests | 48s | 48s | 0s | success |
| Test (macOS) / Checkout | 4s | 4s | 0s | success |
| Test (macOS) / Install | 15s | 15s | 0s | success |
| Test (macOS) / Unit tests | 43s | 42s | -1s | success |
| Lint / Check formatting | 12s | 9s | -3s | success |
| Docs / Build site | — | 17s | — | added (success) |

- Note: Current excluded 3 carried-over job records (91s) from job and rerun totals.
- Note: Current totals include earlier attempts. Rows compare final attempts.
