# Independent evaluation and repository cleanup

## Instructor workflow

1. Import the frozen final V2 workflow into an authorized n8n workspace, configure model credentials, publish the production webhook, and verify it on a non-evaluation task. See n8n_setup.md and final_workflow_freeze.md. Set `N8N_WEBHOOK_URL` in the terminal; optional webhook authentication uses `N8N_AUTH_HEADER_NAME` and `N8N_AUTH_HEADER_VALUE`. Never commit secrets.
2. Prepare a UTF-8 JSON array of tasks with `task_id` (unique string), `question` (string), `pre_text`, `post_text`, `table` (arrays). Gold must be a separate JSON object keyed by task ID with `display_answer`, `exe_ans` (number or categorical string), and `reference_program` (string). Other formats need conversion; do not invent missing references.
3. Validate: `py finqa.py external run "test_tasks.json" "outputs/external/instructor_run" --dry-run`
4. Execute: `py finqa.py external run "test_tasks.json" "outputs/external/instructor_run" --confirm` (may incur model charges). Folder must not already exist. Predictions and operational summary are available even without gold. Interrupted runs require reconciliation before scoring; do not silently drop tasks. Authentication/rate-limit failures stop requests and record remaining tasks as not attempted.
5. Optional telemetry: set HTTPS `N8N_BASE_URL` and `N8N_API_KEY`, then `py finqa.py external collect "outputs/external/instructor_run"`. Missing logs mean unavailable telemetry, not zero usage.
6. Score: `py finqa.py external score "outputs/external/instructor_run" --gold "test_gold.json"`. Uses the unchanged project-v2.0 scorer. Existing score files are not overwritten. The legacy internal split label is development, but the manifest marks the run external. All selected questions remain in the denominator, including failures.
7. Review: `py finqa.py external review "outputs/external/instructor_run"`. Classify eligible unresolved answers, wait for saved indicator, Ctrl+C to stop. Automated incorrect/invalid answers are not eligible under the existing review policy.
8. Report: `py finqa.py external report "outputs/external/instructor_run"`. Open final_summary.html; repeat after review. No gold means no accuracy report; inspect predictions.jsonl and summary.json instead.

Use python3 instead of py on macOS/Linux. Keep private test data and logs out of public Git. The external path is new and needs a live smoke test before instructor use.

## Cleanup checklist

1. Confirm checkpoint pushed and `git status` clean.
2. Copy setup files into existing repository; merge docs and scripts folders, do not replace them. Run `py finqa.py report` and check all three counts and final metrics.
3. Remove only superseded performance_summary and reviewed_summary CSV/HTML files in each evaluation folder, and v1_v2_comparison and v1_v2_reviewed_comparison CSV/HTML in outputs/evaluation. Preview with PowerShell -WhatIf first. Retain final reports, scoring/review CSVs, predictions, manifests, audits, execution logs and workflow exports.
4. Add `__pycache__/`, `*.pyc`, `.env`, `.env.*`, `!.env.example`, `outputs/external/` to .gitignore (preserve existing rules). Remove tracked cache files only. Keep .gitattributes and verify `git lfs ls-files`.
5. Verify README links, dashboard tabs, and independent dry run. Test the external workflow on a small authorized development sample with separate gold before handing off. Inspect logs and exports for credentials/private data before pushing. Git LFS is not a privacy mechanism.
6. Commit via GitHub Desktop and push. Verify a clean checkout can open FINAL_REPORT.html and regenerate reports. Live execution requires authorized credentials and a working endpoint.
