# Reliability milestone: app control and voice

Goal: a dependable Skydive-style assistant delivered in small measured releases. The first supported workflows are browser search/read/summary and a local editor create/save/verify task. General app expertise and Skydive latency parity are not established by these workflows.

## Active backend changes

- App discovery is opt-in with FREEFALL_APP_INVENTORY=1 on the same macOS host as the native client. It scans standard app folders only, emits bounded names marked as untrusted metadata, and exposes exact local /apps and Freefall apps commands without a model call. Discovery does not imply control permission or complete coverage.
- Command-tagged focus is trusted only through a successful native ACK. An ACK/focus receive-time race no longer invalidates causal ordering. Old, unsent, future and unknown focus still fail closed.
- Focus may arrive shortly after the frame acknowledging an action. The coordinator waits locally for at most 350 ms before planning and at most 1.25 s for eligible type-to-Return focus refresh. It keeps normal safety assessment and does not adopt a changed app or bypass a privacy hold.
- Planner hints refresh the current app every round. Field contents, titles, dialogs, values and consent data are not sent as focus metadata; only the generic fresh role is included.
- Instant-command receipts and bubbles preserve actual failure reasons. Manual takeover reports why work stopped instead of leaving an apparently active request.
- Speech-off fallback messages correctly describe native on-device speech followed by the selected planner; they no longer incorrectly call hosted ChatGPT a local model.

## Native voice fix staged, not active

ClientSession now tracks pending on-device recognition, cancels it at Stop/disconnect/takeover, and rejects late recognition from an obsolete generation. Swift regression cases are staged. Under the no-rebuild instruction, no native compilation, test execution, signing or installation occurred. Do not describe this native fix as deployed.

## Token and release policy

Run offline regressions before a bounded real-model test. Retry only after evidence identifies a changed failure condition. Retain at most one stale-target recovery and stop for persistent holds, missing apps, missing permissions, login requirements and no progress. Log command failures, takeovers, planning rounds, elapsed time and provider-reported tokens; provider token counts are not billing estimates.

A release candidate requires an independently verified saved document (path and exact content), accurate terminal task status, a tested Stop path, and an explicit supported-workflow list. A typed task is not evidence that real microphone input works. Keep rollback copies of the runtime backend. Ship no credentials, recordings, private documents or local account configuration.

Future work: repeat the workflow across varied app states, add document/form verification and compact persistent task state, then interruptible voice and software coaching. CAD/printing and live translation are separate later milestones.

## Preview 2: exact editor commands without a planner

When the current macOS app is TextEdit, “new text document” maps to Cmd+N and “save this document” maps to Cmd+S through the existing gate and native acknowledgements. Compound requests and other apps are not silently treated as these shortcuts. New-document creation still uses the editor's current format preferences; saving an untitled document opens its Save dialog, rather than choosing a filename or destination without instruction.

The local control helper accepts `--instant` to forbid planner fallback. This mode requires the local safety checker and no provider, decider or task override. Unsupported requests are rejected before a planner is initialized. Native voice recognition still has its separate microphone requirements; these aliases describe recognized text handling.

Validation: 238 Python checks passed, one skipped. Changed Python files pass pinned Ruff lint and formatting checks. Live `--instant open TextEdit` and `--instant save this document` each completed in 0.1 seconds with zero planning rounds. The existing test document's exact content stayed unchanged. An unsupported strict-instant request was rejected, and telemetry recorded no model turns during these checks. This release does not add a new native binary or change credentials/permissions.
