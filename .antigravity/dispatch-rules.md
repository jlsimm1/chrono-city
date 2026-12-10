# Big Dev Dispatch — Mandatory Mailbox Report-Back Rule

Every Antigravity / Kit / Watch / Code session executing a brief from **Big Dev Dispatch** MUST follow these rules:

1. **Claim Before Work:**
   - Pull active briefs via `C:\Menu\Jeff AI\Gemini\Dispatch\dispatch.cmd pull` (only `Status: QUEUED` briefs may be claimed unless `--force` is explicitly approved).
   - Verify your `inbox\<agent-slug>\active_brief.md` matches the assigned `Dispatch ID` and `Target Workspace`.

2. **Mandatory Report-Back Before Completion:**
   - **No brief counts as complete** until a structured report is pushed to `Big Dev Dispatch — Reports` via:
     ```powershell
     & "C:\Menu\Jeff AI\Gemini\Dispatch\dispatch.cmd" push --file <report.md> --dispatch-id <DISP-ID> --agent <AgentName> --status COMPLETED
     ```
   - If blocked or failing after checks, push an explicit escalation report with `--status BLOCKED` explaining the exact blocker.

3. **Zero-Secret Hygiene:**
   - NEVER include `.env` values, `AGY_WHM_API_TOKEN`, `FTP_PASSWORD`, `APP_KEY=base64:`, OAuth client secrets/tokens, private keys, or raw Bearer/WHM headers in reports, logs, or commits.
   - `kit_dispatch.py push` enforces a pre-upload secret scanner and aborts non-zero on match.

4. **3-Tier Autonomy Gates:**
   - **Tier 0:** Read-only audits/diagnostics only (`watch_audit.py --push-report`, `kit_provision.py slots`, `kit_provision.py autossl-status`).
   - **Tier 1:** Staged/scoped code & config sprints (hard max-2-retry limit before `BLOCKED`).
   - **Tier 2:** Strict Human Executive Gate (WHM `createacct`, cPanel termination, domain cutovers, plan upgrades, credential rotations) — NEVER auto-execute without explicit human sign-off.
