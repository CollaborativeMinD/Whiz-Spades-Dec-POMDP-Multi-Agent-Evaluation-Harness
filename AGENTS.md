# AGENTS.md

- Keep changes within the assigned scope. Read [the protocol](harness/BASELINE_PROTOCOL.md) and [runbook](Runbook.md) before changing behavior.
- Keep game legality, scoring, and commits in the engine. Models choose an index from the active seat’s legal menu. Bind each effect to its game, seat, epoch, and observation. A single legal action bypasses inference.
- Reserve before dispatch. Preserve token and deadline limits, exact model and pinned-route checks, one effect per epoch, and the target-100 canary before play. HOLD on failed admission. Preserve reservations and evidence. Stop for operator reconciliation before further paid work.
- Use fixtures and HTTP mocks by default. Live calls, paid runs, publication, and merges require explicit authority. Keep credentials, private observations, unreleased seeds, and raw evidence out of Git and public outputs.
- Preserve canonical request hashing and action bindings. Treat SHA-256 and replay as consistency evidence. Keep provider provenance claims tied to independently trusted records.
- Keep the npm lockfile, source-drift patch checks, and license aligned. Run the engine, unittest, and pytest commands in the runbook. Report the tested commit and each result. Treat absent CI evidence as unverified.
