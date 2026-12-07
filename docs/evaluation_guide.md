# Evaluation guide

## Completed evaluation

The matched development sample contains 500 questions per version; the V2 holdout contains 828. The dataset is separated by report group. The consolidated audit records the selected executions and duplicate handling. The frozen scoring policy is `project-v2.0`. Manual review applies only to valid unresolved answers; invalid outputs remain in the denominator.

## Reproduce reports from saved scores

From the repository root run `py finqa.py report` (or `python3 finqa.py report`). This regenerates summaries, comparison and master HTML from existing scored CSVs and review decisions. It does not call n8n or alter the frozen scorer.

## Review

Run `py finqa.py review v1`, `py finqa.py review v2` or `py finqa.py review holdout`. The local browser interface allows inspection and editing of originally unresolved answers. Changes save to local CSVs. Stop with Ctrl+C and regenerate reports. Preserve the submitted review decisions if experimenting.

## Technical modules

| Script | Purpose |
|---|---|
| split_finqa_step3_commented.py | Report-group split |
| plan_finqa_batches.py | Batch manifests |
| run_finqa_batch.py | Webhook execution |
| collect_finqa_executions.py | n8n execution evidence |
| consolidate_finqa_results.py | Execution selection and audit |
| score_finqa_results.py | Historical scoring implementation |
| score_finqa_results_v2.py | Final scoring policy |
| review_finqa_answers.py | Manual adjudication |
| summarize_finqa_scores.py | Individual reports |
| compare_finqa_versions.py | Matched development comparison |

Use `--help` on the relevant script to inspect its CLI. Live reproduction requires the dataset, batch plans, configured n8n workflows and authorized credentials. See [n8n setup](n8n_setup.md) and [freeze record](final_workflow_freeze.md). Do not modify frozen files to reproduce the submitted experiment.

## Interpretation

Automated accuracy counts confirmed correct answers over all planned questions. Adjudicated accuracy incorporates human decisions on unresolved valid answers. Review flags are diagnostic and differ from unresolved answers. Token averages exclude missing telemetry; runtime sums are not elapsed wall-clock batch durations. V2 holdout token coverage is 803/828.
