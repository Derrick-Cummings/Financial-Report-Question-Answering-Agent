# Financial Report Question Answering Agent (FinQA)

CIS8694 | Group Project

## 1. Project Overview

FinQA answers financial questions using financial report text, tables and a calculator. We developed and evaluated two versions of the agent:

- **V1:** A solver that identifies relevant evidence and calculates an answer.
- **V2:** Adds an independent review step, a limited retry, answer formatting and consistency checks.

V2 was selected as the final agent because its answers were easier to assess automatically, reducing the need for manual review.

## 2. Repository Guide

| File or folder | Purpose |
|---|---|
| [FINAL_REPORT.html](FINAL_REPORT.html) | Main interactive evaluation dashboard |
| [finqa.py](finqa.py) | Starting point for generating reports, reviewing answers and evaluating new data |
| [data/](data/) | Dataset, development and holdout splits, and batch plans |
| [workflows/](workflows/) | V1, V2 and final n8n workflows |
| [prompts/](prompts/) | Instructions used by the agents |
| [scripts/](scripts/) | Execution, scoring, review and reporting scripts |
| [outputs/v1/](outputs/v1/), [outputs/v2/](outputs/v2/), [outputs/holdout/](outputs/holdout/) | Original evaluation runs |
| [outputs/evaluation/](outputs/evaluation/) | Consolidated results, scores, manual reviews, reports and supporting evidence |
| `outputs/external/` | Independent evaluations created locally when needed; excluded from Git |
| [docs/](docs/) | Setup instructions and detailed evaluation documentation |

The final agent is available in [workflows/final/final_finqa_workflow.json](workflows/final/final_finqa_workflow.json). Its instructions are in [prompts/final/](prompts/final/).

## 3. Key Results

| Evaluation | Questions | Automated accuracy | Accuracy after manual review |
|---|---:|---:|---:|
| V1 Development | 500 | 53.00% | 78.40% |
| V2 Development | 500 | 73.20% | 77.20% |
| V2 Holdout | 828 | 74.28% | 77.42% |

- V2 improved automated development accuracy by 20.20 percentage points, although accuracy after manual review was 1.20 percentage points lower than V1.
- V2 holdout automated accuracy exceeded the 74% course benchmark by 0.28 percentage points.
- V2 required more processing time and tokens than V1.

Automated accuracy counts answers confirmed correct by the scoring script. Accuracy after manual review also includes eligible unresolved answers confirmed correct by a reviewer. Both use all selected questions as the denominator, including invalid outputs.

## 4. View the Evaluation Dashboard

Download or clone the repository and open `FINAL_REPORT.html` in a browser. No Python, API credentials or model execution is needed to view the completed reports. GitHub's ordinary file preview does not run the interactive dashboard.

Use the navigation ribbon to switch between Overview, V1 Development, V2 Development, V1 vs V2, Holdout, Independent, and Review & Data. Use **Print selected report** to print or save the selected report as a PDF. Individual report titles are intended to appear in print even when hidden on screen.

Individual reports can also be opened locally:

- [V1 Development](outputs/evaluation/v1_development/final_summary.html)
- [V2 Development](outputs/evaluation/v2_development/final_summary.html)
- [V1 vs V2](outputs/evaluation/final_v1_v2_comparison.html)
- [V2 Holdout](outputs/evaluation/v2_holdout/final_summary.html)

To regenerate the reports, open a terminal in the repository root with Python 3 installed:

```powershell
py finqa.py report
```

On macOS/Linux, use `python3` instead of `py` throughout this guide. Regenerating existing reports does not run the model or consume API credits.

## 5. Review Answers

The Review & Data tab links to scores and saved reviews. To open the browser-based review interface, run one of the following commands from the repository root:

```powershell
py finqa.py review v1
py finqa.py review v2
py finqa.py review holdout
```

Select the relevant evaluation. The interface allows eligible unresolved answers to be classified as correct or incorrect and notes to be saved. Answers already classified automatically as incorrect or invalid are not eligible for this review process.

The original project reviews are complete. If inspecting them, avoid changing saved decisions unless a correction is intended. Wait for the saved indicator before closing the interface, press `Ctrl+C` in the terminal to stop it, and run `py finqa.py report` after any changes.

## 6. Evaluate the Agent on New Data

Independent evaluation uses the final V2 workflow and keeps new results separate from the original project results. The terminal is used to validate, run and score new data; the browser is used to review answers and view reports.

### Step 1 — Prepare the input

Provide a JSON file (for example, `test_tasks.json`) containing a list of questions. Each question needs a unique `task_id`, a `question`, and the `pre_text`, `post_text` and `table` lists. See the [independent evaluation guide](docs/independent_evaluation.md) for the required format. Other file formats must be converted first.

### Step 2 — Validate the input without running the model

```powershell
py finqa.py external run "test_tasks.json" "outputs/external/professor_test" --dry-run
```

This checks the input format without contacting n8n, creating a run folder or consuming API credits. It does not check answer accuracy.

### Step 3 — Run the final agent

Import the [final workflow](workflows/final/final_finqa_workflow.json) into an authorized n8n workspace, configure model credentials and publish the workflow. See the [n8n setup guide](docs/n8n_setup.md). Use the production webhook URL for the final V2 workflow:

```powershell
$env:N8N_WEBHOOK_URL = "PASTE_PRODUCTION_WEBHOOK_URL"
py finqa.py external run "test_tasks.json" "outputs/external/professor_test" --confirm
```

On macOS/Linux, set the URL using `export N8N_WEBHOOK_URL="PASTE_PRODUCTION_WEBHOOK_URL"` instead. Use a new output folder for each run. This step requires authorized access and may consume API credits. Never commit credentials.

### Step 4 — Score the answers

If reference answers are available, provide them in a separate JSON file (for example, `test_gold.json`) keyed by task ID, with `display_answer`, `exe_ans` and `reference_program` for each question.

```powershell
py finqa.py external score "outputs/external/professor_test" --gold "test_gold.json"
```

Reference answers are used only for local scoring and are never sent to the agent. Without reference answers, predictions and a run summary are still available, but accuracy cannot be calculated. Detailed execution records can optionally be collected before scoring; see the independent evaluation guide.

### Step 5 — Review unresolved answers

```powershell
py finqa.py external review "outputs/external/professor_test"
```

Review eligible unresolved answers in the browser, wait for decisions to save and press `Ctrl+C` in the terminal when finished.

### Step 6 — Generate and view the report

```powershell
py finqa.py external report "outputs/external/professor_test"
py finqa.py
```

The first command generates the independent report and updates the master dashboard. The second opens the master dashboard. Select **Independent** in the navigation ribbon to view the new report. If multiple independent reports have been generated in separate folders directly under `outputs/external/`, select the desired run from the dropdown. Repeat report generation after updating reviews.

Independent results remain local and separate from the project evaluations. They are not automatically published online. Do not commit private input files, reference answers, execution logs or a dashboard containing private independent results.

## 7. Evaluation Methodology

- Development and holdout data were separated by financial report group to avoid overlap.
- V1 and V2 were compared using the same 500 development questions.
- The final V2 workflow was evaluated on all 828 holdout questions.
- The same final scoring policy was used for both versions and the holdout evaluation.
- Manual review resolved eligible answers that could not be classified automatically.

The documented last workflow edit preceded holdout testing. See the [freeze record](docs/final_workflow_freeze.md) for the workflow version and supporting details.

## 8. Limitations

- Manual review involves human judgment. Automated and manually reviewed accuracy are therefore reported separately.
- V2 improved automatic assessment of answers but did not improve manually reviewed development accuracy.
- Token usage records are available for 803 of 828 holdout questions. Runtime totals represent the sum of recorded question runtimes, not elapsed batch time.
- Independent input validation and reporting can be tested offline. Live independent evaluation on an unseen dataset has not been verified end to end. Interrupted runs require reconciliation before scoring.
- Independent evaluation requires the expected input format and a working, authorized V2 workflow. The runner does not independently verify which workflow the supplied URL points to.

## 9. Supporting Documentation

- [n8n setup](docs/n8n_setup.md)
- [Evaluation guide](docs/evaluation_guide.md)
- [Independent evaluation and cleanup guide](docs/independent_evaluation.md)
- [Final workflow freeze record](docs/final_workflow_freeze.md)
