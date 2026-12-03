# OpenClaw 2026.12.1 compatibility

Goal: execute Notion task D2 without activating a schedule or contacting a model/channel.
Base: 714ef8973d0576611844a6f7f0b6cd3f91d21c7e.
Spec: https://app.notion.com/p/42ba149306ca8126abeff22f275f1776

- [ ] Reproduce installer failures: failed/malformed job listing, disabled duplicate,
  dry-run requiring a live gateway, and unsafe replacement after failed validation.
- [ ] Pin OpenClaw/Node and verify the actual CLI, config, model and job schema.
- [ ] Correct only proven defects, retain strict fallback policy, disable jobs on
  creation, and require explicit later activation. Edit existing jobs in place.
- [ ] Replace the invalid service command with a foreground gateway and explicit
  persistent state/config paths. Document writable paths and runtime boundaries.
- [ ] Run targeted regressions, pinned-CLI offline/Linux smoke (restart + persisted
  disabled job; no model calls), full Linux test matrix and existing validation.
- [ ] Publish reviewable corrections on a separate branch/PR; preserve main.
- [ ] Update D2 and existing project results/next step with evidence and remaining
  host-specific checks. Preserve all existing task/project relations.

Decisions: use the approved D2 scope directly; no new deployment design, provider,
host or spending decision is made here. A missing executable/model/config must fail
visibly. A mock CLI proves installer branching only; actual CLI/RPC and Linux CI
provide compatibility evidence. Real Docker isolation, external target and host
reboot acceptance stay in D3/D5/D7.
