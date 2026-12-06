"""Run FinQA development tasks against an existing n8n webhook. Python 3.9+."""
import argparse
import csv
import io
import zipfile
import hashlib
import json
import math
import os
import random
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

FIELDS = ('task_id', 'question', 'pre_text', 'post_text', 'table')
RESULT_FIELDS = ('task_id', 'arithmetic_expression', 'calculator_result', 'final_answer', 'evidence_used', 'trace')
ROOT = Path(__file__).resolve().parent.parent

def load_tasks(path):
    raw = path.read_bytes()
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError('Expected a JSON array of task objects; inspect the dataset format.')
    tasks = {}
    for row in rows:
        if not isinstance(row, dict) or any(k not in row for k in FIELDS):
            raise ValueError('Task missing required fields: ' + ', '.join(FIELDS))
        task = {k: row[k] for k in FIELDS}  # Never forward gold or extra fields.
        tid = task['task_id']
        if not isinstance(tid, str) or not tid or tid in tasks:
            raise ValueError('Invalid or duplicate task ID: ' + str(tid))
        if not isinstance(task['question'], str) or any(not isinstance(task[k], list) for k in FIELDS[2:]):
            raise ValueError('Unexpected evidence format for ' + tid)
        tasks[tid] = task
    return tasks, hashlib.sha256(raw).hexdigest()

def same_content_digests(path):
    """SHA-256 of the task file as stored and with the other line-ending convention.
    Windows (CRLF) and Mac/Linux (LF) checkouts of the same file hash differently."""
    raw = path.read_bytes()
    lf = raw.replace(b'\r\n', b'\n')
    return {hashlib.sha256(raw).hexdigest(), hashlib.sha256(lf).hexdigest(), hashlib.sha256(lf.replace(b'\n', b'\r\n')).hexdigest()}

def load_report_groups():
    with zipfile.ZipFile(ROOT / 'data/raw/finqa_dataset.zip') as z:
        names = [n for n in z.namelist() if Path(n).name == 'FinQA_Training_Report_Groups.csv']
        if len(names) != 1:
            raise ValueError('Expected one report-group CSV')
        mapping = {}
        for row in csv.DictReader(io.StringIO(z.read(names[0]).decode('utf-8-sig'))):
            tid, group = row['task_id'].strip(), row['report_group'].strip()
            if not tid or not group or tid in mapping:
                raise ValueError('Invalid report-group mapping')
            mapping[tid] = group
        return mapping

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--split', choices=['development','holdout'], default='development')
    p.add_argument('--allow-holdout', action='store_true')
    p.add_argument('--version', choices=['v1','v2'], default='v1')
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--sample', type=int)
    mode.add_argument('--task-id', nargs='+')
    mode.add_argument('--ids-file', type=Path, help='JSON array of IDs or previous manifest.json')
    mode.add_argument('--all', action='store_true')
    mode.add_argument('--lookup', help='Print one task locally; no API call')
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--timeout', type=float, default=120)
    p.add_argument('--delay', type=float, default=1)
    p.add_argument('--confirm-all', action='store_true')
    args = p.parse_args()
    if args.timeout <= 0 or args.delay < 0: p.error('Invalid timeout or delay')
    if args.split == 'holdout' and not args.allow_holdout: p.error('Holdout reserved for final evaluation; explicit --allow-holdout required')
    tasks, digest = load_tasks(ROOT / 'data/splits' / (args.split + '_tasks.json'))
    if args.lookup:
        if args.lookup not in tasks: p.error('Unknown task ID')
        print(json.dumps(tasks[args.lookup], indent=2, ensure_ascii=False)); return
    batch_number = None
    selection_seed = args.seed
    if args.sample is not None:
        if not 1 <= args.sample <= len(tasks): p.error('Sample size out of range')
        ids = random.Random(args.seed).sample(sorted(tasks), args.sample)
    elif args.task_id: ids = args.task_id
    elif args.ids_file:
        obj = json.loads(args.ids_file.read_text(encoding='utf-8'))
        if isinstance(obj, dict):
            if obj.get('split', args.split) != args.split: p.error('Manifest split mismatch')
            if obj.get('dataset_sha256') not in same_content_digests(ROOT / 'data/splits' / (args.split + '_tasks.json')): p.error('Dataset differs from previous manifest')
            batch_number = obj.get('batch_number')
            selection_seed = obj.get('seed')
            obj = obj.get('task_ids')
        if not isinstance(obj, list) or not all(isinstance(x,str) for x in obj): p.error('Expected a list of task IDs')
        ids = obj
    else:
        if not args.confirm_all and not args.dry_run: p.error('Full run requires --confirm-all and team budget approval')
        ids = sorted(tasks)
    if not ids or len(set(ids)) != len(ids) or any(i not in tasks for i in ids): p.error('Empty, duplicate or unknown task IDs')
    mapping = load_report_groups()
    if any(t not in mapping for t in ids): p.error('Missing report-group mapping')
    model_config = {k: os.environ.get(v) for k,v in {'model_name':'FINQA_MODEL_NAME','thinking':'FINQA_THINKING','max_iterations':'FINQA_MAX_ITERATIONS','workflow_revision':'FINQA_WORKFLOW_REVISION'}.items()}
    url = os.environ.get('N8N_WEBHOOK_URL', '')
    if not args.dry_run and (not url.startswith('https://') or '/webhook-test/' in url):
        p.error('Set N8N_WEBHOOK_URL to the approved HTTPS production webhook')
    header = os.environ.get('N8N_AUTH_HEADER_NAME')
    secret = os.environ.get('N8N_AUTH_HEADER_VALUE')
    if bool(header) != bool(secret): p.error('Set both authentication header variables or neither')
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '_' + uuid.uuid4().hex[:8]
    folder = ROOT / 'outputs' / args.version / run_id if args.split == 'development' else ROOT / 'outputs' / 'holdout' / args.version / run_id
    folder.mkdir(parents=True)
    manifest = dict(run_id=run_id, version=args.version, split=args.split, dataset_sha256=digest, seed=selection_seed, batch_number=batch_number, model_config=model_config, task_ids=ids, dry_run=args.dry_run, timeout=args.timeout, delay=args.delay)
    (folder/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(f'Selected {len(ids)} tasks. Manifest: {folder / "manifest.json"}')
    if args.dry_run: return
    counts = {}
    with (folder/'predictions.jsonl').open('w', encoding='utf-8') as out:
        for n, tid in enumerate(ids, 1):
            task = tasks[tid]
            record = dict(task_id=tid, run_id=run_id, version=args.version, split=args.split, batch_number=batch_number, report_group=mapping[tid], model_config=model_config, n8n_execution_id=None, input=task, started_at=datetime.now(timezone.utc).isoformat(), status='request_error')
            start = time.monotonic()
            headers = {'Content-Type':'application/json'}
            if header: headers[header] = secret
            try:
                req = Request(url, data=json.dumps(task).encode('utf-8'), headers=headers, method='POST')
                with urlopen(req, timeout=args.timeout) as response:
                    record['http_status'] = response.status
                    record['n8n_execution_id'] = response.headers.get('X-FinQA-Execution-ID')
                    record['raw_response'] = response.read().decode('utf-8', errors='replace')
                record['status'] = 'invalid_output'
                result = json.loads(record['raw_response'])
                record['response'] = result
                if not isinstance(result, dict) or any(k not in result for k in RESULT_FIELDS): raise ValueError('Missing result fields')
                if result['task_id'] != tid: raise ValueError('Returned task ID mismatch')
                val = result['calculator_result']
                if isinstance(val,bool) or not isinstance(val,(int,float)) or not math.isfinite(val): raise ValueError('Invalid calculator result')
                if any(not isinstance(result[k],str) or not result[k].strip() for k in ('arithmetic_expression','final_answer','evidence_used','trace')): raise ValueError('Expected nonempty text result fields')
                record['status'] = 'valid_output'
            except HTTPError as e:
                record['http_status'] = e.code
                record['n8n_execution_id'] = e.headers.get('X-FinQA-Execution-ID') if e.headers else None
                record['error'] = f'HTTP {e.code}'
                record['raw_response'] = e.read().decode('utf-8', errors='replace')
            except Exception as e:
                # Avoid leaking endpoint URLs or authentication details in error strings.
                record['error'] = str(e) if record['status']=='invalid_output' else type(e).__name__
            record['runtime_seconds'] = round(time.monotonic()-start, 3)
            out.write(json.dumps(record, ensure_ascii=False)+'\n'); out.flush()
            status = record['status']; counts[status] = counts.get(status,0)+1
            print(f'[{n}/{len(ids)}] {tid}: {status}', flush=True)
            if record.get('http_status') in (401,403,404,429):
                print('Stopping on authentication, endpoint or rate-limit error; inspect before retrying.'); break
            if n < len(ids): time.sleep(args.delay)
    summary = dict(selected=len(ids), attempted=sum(counts.values()), counts=counts)
    (folder/'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(summary, indent=2))

if __name__ == '__main__': main()
