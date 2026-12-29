# Scheduled workflow health

The [static live probe](live-schedule.md) checks how a suite is wired.
This companion checks what actually ran on GitHub. Its inventory is the
repositories section from the same portfolio manifest as PR health.
Archived entries are reported separately. No copied list of repositories,
no synthetic pushes and no issue or comment writes.

## Read-only sweep

Use Python 3.11+ with PyYAML installed from the locked lint requirements.
Run from the auditor checkout. The sibling portfolio checkout is trusted code.

```sh
python ../swiss-public-data-mcp/scripts/coverage_manifest.py --format json > manifest.json
python scripts/schedule_health.py --manifest manifest.json --json-out schedule-health.json
```

Use GITHUB_TOKEN with read access to Contents, Actions and metadata on all
targets. The daily job uses PORTFOLIO_READ_TOKEN. The same command can run
on an independent timer to detect a missed auditor run. Alert on absent
reports after 36 hours. Avoid overlapping invocations. No write token belongs
in the audit environment.

* Exit 0 means no workflow alerts. Review 45/53 day push-age warnings in
  the summary. These are heuristics, not GitHub disablement deadlines.
* Exit 1 means at least one workflow needs attention. Review the last
  completed run URL and check for a second consecutive failure. A newly
  started run cannot hide an overdue completion. A manual run cannot stand
  in for a scheduled run. A skipped result is not a pass.
  The job leaves out its own earlier `failure`: it only repeats what an earlier
  sweep found, and counting it would keep the job red for good. If its own run
  is missing, late, cancelled or timed out, that is still an alert. The job
  knows itself by `GITHUB_WORKFLOW_REF`; a sweep outside Actions judges it like
  any other workflow.
* Exit 2 or a missing report means incomplete coverage. Check credentials,
  API limits, malformed YAML and unsupported frequencies first. A 403 or
  an unreadable tree must never appear as a healthy repository.

The reader checks every workflow on the default branch, including mixed
CI and scheduled workflows. It recognises one daily, weekly or ten-minute
schedule per file with respective limits of 36, 192 and 36 hours. The
ten-minute limit follows what GitHub delivers, not what the cron asks for:
`telegram-intake.yml` started 2.8 to 25 hours apart over 99 gaps up to
2026-12-28, so the earlier limit of 2 hours was always exceeded. Multiple
or unknown schedules require review. The JSON includes per-workflow status, latest
start, latest completed result and URL. Protect the report as inventory.

## Optional expectation in each target

Track `.github/live-monitor.json` alongside its workflow. This makes deletion
or drift of the expected schedule visible even when other schedules survive.

```json
{
  "workflow": "live-tests.yml",
  "sources": ["api.example.org"],
  "max_age_hours": 36,
  "expected_cron": "17 4 * * *"
}
```

The policy is data only. It cannot grant write access. If both the workflow
and its policy are deleted the dynamic inventory alone cannot detect it.
Review removals together. Repositories without a policy get generic checks.

## Recovery and independent pilot

Run from a trusted checkout. Inspect one exact target at a time. Examples
below are dry runs. Never treat API errors as approval to repair.

```sh
python scripts/schedule_recovery.py enable OWNER/REPO live-tests.yml
python scripts/schedule_recovery.py dispatch OWNER/REPO live-tests.yml
```

Only after explicit approval, supply SCHEDULE_WRITE_TOKEN scoped to Actions
write on that repository and repeat with `--apply`. Enabling requires
`disabled_inactivity`, checks the resulting state and does not start a run.
Manual disables, forks and archives are protected. Dispatch is a fallback
for an overdue active workflow with a matching policy and manual trigger.
A recent run, including a manual one, blocks duplicate dispatch. Serialise
writers externally. Recheck Actions after a timeout before any retry.
A manual run can create or update issues under the target's own permissions.
Confirm the next genuine scheduled run separately.

For an external pilot use an independent timer in read-only mode first.
Review two natural cycles against the expected sources, then grant narrowly
scoped recovery only to approved targets. Keep native schedules in place
during fallback testing. Stop the external timer and revoke its write token
to roll back. Do not remove native triggers without changing the event and
freshness contract first.
