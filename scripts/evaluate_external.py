"""Independent evaluation; never writes to the original evaluation folders."""
import argparse, json, os, sys, subprocess, shutil, hashlib, time, math
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from run_finqa_batch import load_tasks, RESULT_FIELDS
ROOT=Path(__file__).resolve().parent.parent

def call(name,*args):
    subprocess.run([sys.executable,str(ROOT/'scripts'/name),*map(str,args)],check=True,cwd=ROOT)

def run(a):
    tasks,_=load_tasks(a.tasks)
    if not tasks: raise ValueError('Empty task file')
    if a.dry_run: print(f'Validated {len(tasks)} tasks; no requests sent.'); return
    if not a.confirm: raise ValueError('Live execution requires --confirm')
    url=os.environ.get('N8N_WEBHOOK_URL','')
    if not url.startswith('https://') or '/webhook-test/' in url: raise ValueError('Set approved HTTPS production webhook')
    h=os.environ.get('N8N_AUTH_HEADER_NAME'); s=os.environ.get('N8N_AUTH_HEADER_VALUE')
    if bool(h)!=bool(s): raise ValueError('Set both auth variables or neither')
    if a.timeout<=0 or a.delay<0: raise ValueError('Invalid timeout/delay')
    d=a.run_dir.resolve(); d.mkdir(parents=True,exist_ok=False)
    tp=d/'tasks.json'; tp.write_text(json.dumps(list(tasks.values()),ensure_ascii=False),encoding='utf-8')
    # Legacy scorer requires a recognized split label; this is NOT development data.
    manifest=dict(version='v2',split='development',evaluation_type='external',dataset_sha256=hashlib.sha256(tp.read_bytes()).hexdigest(),task_ids=list(tasks),run_id=d.name,model_config={k:os.environ.get(v) for k,v in [('model_name','FINQA_MODEL_NAME'),('workflow_revision','FINQA_WORKFLOW_REVISION')]})
    (d/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    stopped=False; counts={}; times=[]
    with (d/'predictions.jsonl').open('x',encoding='utf-8') as f:
        for i,(tid,t) in enumerate(tasks.items(),1):
            r=dict(task_id=tid,version='v2',split='development',evaluation_type='external',input=t,run_id=d.name,status='not_attempted' if stopped else 'request_error',n8n_execution_id=None)
            if not stopped:
                start=time.monotonic(); headers={'Content-Type':'application/json'}
                if h: headers[h]=s
                try:
                    with urlopen(Request(url,data=json.dumps(t).encode(),headers=headers,method='POST'),timeout=a.timeout) as resp:
                        r.update(http_status=resp.status,n8n_execution_id=resp.headers.get('X-FinQA-Execution-ID'),raw_response=resp.read().decode('utf-8',errors='replace'))
                    r['status']='invalid_output'; v=json.loads(r['raw_response']); r['response']=v
                    if not isinstance(v,dict) or any(k not in v for k in RESULT_FIELDS) or v['task_id']!=tid: raise ValueError('Invalid result schema')
                    n=v['calculator_result']
                    if isinstance(n,bool) or not isinstance(n,(int,float)) or not math.isfinite(n): raise ValueError('Invalid calculator result')
                    if any(not isinstance(v[k],str) or not v[k].strip() for k in ('arithmetic_expression','final_answer','evidence_used','trace')): raise ValueError('Invalid text fields')
                    r['status']='valid_output'
                except HTTPError as e:
                    r['http_status']=e.code; r['error']=f'HTTP {e.code}'; stopped=e.code in (401,403,404,429)
                except Exception as e: r['error']=type(e).__name__
                r['runtime_seconds']=round(time.monotonic()-start,3); times.append(r['runtime_seconds'])
            counts[r['status']]=counts.get(r['status'],0)+1; f.write(json.dumps(r,ensure_ascii=False)+'\n'); f.flush(); print(f'{i}/{len(tasks)} {tid}: {r["status"]}',flush=True)
            if not stopped and i<len(tasks): time.sleep(a.delay)
    (d/'summary.json').write_text(json.dumps(dict(selected=len(tasks),counts=counts,attempted=len(times),average_runtime_seconds=sum(times)/len(times) if times else None),indent=2),encoding='utf-8')

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='action',required=True)
    r=sub.add_parser('run'); r.add_argument('tasks',type=Path); r.add_argument('run_dir',type=Path); r.add_argument('--dry-run',action='store_true'); r.add_argument('--confirm',action='store_true'); r.add_argument('--timeout',type=float,default=300); r.add_argument('--delay',type=float,default=1)
    for action in ('collect','score','review','report'):
        q=sub.add_parser(action); q.add_argument('run_dir',type=Path)
        if action=='score': q.add_argument('--gold',type=Path,required=True)
    a=p.parse_args()
    if a.action=='run': return run(a)
    d=a.run_dir.resolve(); m=json.loads((d/'manifest.json').read_text());
    if m.get('evaluation_type')!='external': raise ValueError('Not an independent evaluation folder')
    pred=d/'predictions.jsonl'; scores=d/'scored_results_v2.csv'; reviews=d/'manual_reviews.csv'
    if a.action=='collect': call('collect_finqa_executions.py',pred)
    elif a.action=='score':
        g=json.loads(a.gold.read_text(encoding='utf-8-sig')); rows=[json.loads(l) for l in pred.read_text(encoding='utf-8').splitlines()]; ids=m['task_ids']
        if len(rows)!=len(ids) or {r['task_id'] for r in rows}!=set(ids): raise ValueError('Incomplete run; do not report accuracy until reconciled')
        if not isinstance(g,dict) or any(t not in g or not isinstance(g[t],dict) or any(k not in g[t] for k in ('display_answer','exe_ans','reference_program')) for t in ids): raise ValueError('Gold must contain all task IDs and required reference fields')
        call('score_finqa_results_v2.py',pred,'--tasks',d/'tasks.json','--gold',a.gold.resolve(),'--out',scores)
    elif a.action=='review': call('review_finqa_answers.py',scores,'--reviews',reviews)
    else:
        args=['--out',d/'final_summary.csv'];
        if reviews.exists(): args+=['--reviews',reviews]
        call('summarize_finqa_scores.py',scores,*args)
        hp=d/'final_summary.html'; hp.write_text(hp.read_text(encoding='utf-8').replace('Development performance','Independent evaluation performance').replace('Development Performance','Independent Evaluation Performance'),encoding='utf-8')
        import webbrowser; webbrowser.open(hp.as_uri())
if __name__=='__main__': main()
