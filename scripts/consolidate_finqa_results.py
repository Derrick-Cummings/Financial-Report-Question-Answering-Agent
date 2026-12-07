"""Select first completed execution per planned task; preserve originals."""
import argparse, json, hashlib, csv, html
from pathlib import Path
from datetime import datetime
from collections import defaultdict, Counter

def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def lines(p): return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x.strip()]
def stamp(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('Timestamp must include timezone')
    return d

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version',choices=['v1','v2'],required=True);p.add_argument('--split',choices=['development','holdout'],required=True)
    p.add_argument('--runs',type=Path,required=True);p.add_argument('--plan',type=Path,required=True);p.add_argument('--batches',type=int,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--tasks-dir',type=Path,default=Path('data/splits'));p.add_argument('--allow-holdout',action='store_true');p.add_argument('--freeze-at');p.add_argument('--revision');p.add_argument('--accept-unverified',action='store_true',help='Explicitly attest eligible workflow configuration and completed HTTP responses when logs unavailable');a=p.parse_args()
    if a.split=='holdout' and (not a.allow_holdout or a.version!='v2' or not a.freeze_at):p.error('Holdout requires V2, --allow-holdout and --freeze-at')
    if not a.revision and not a.accept_unverified:p.error('Specify --revision or explicitly attest configuration with --accept-unverified')
    freeze=stamp(a.freeze_at) if a.freeze_at else None
    tp=a.tasks_dir/f'{a.split}_tasks.json';digest=hashlib.sha256(tp.read_bytes()).hexdigest(); tasks={r['task_id']:r for r in read(tp)}
    other={r['task_id'] for r in read(a.tasks_dir/('holdout_tasks.json' if a.split=='development' else 'development_tasks.json'))}
    if tasks.keys() & other:raise ValueError('Split overlap')
    planned={}
    for i in range(1,a.batches+1):
        m=read(a.plan/f'batch_{i:03d}.json')
        if m['split']!=a.split or m['dataset_sha256']!=digest:raise ValueError('Batch split/hash mismatch')
        for t in m['task_ids']:
            if t in planned or t not in tasks:raise ValueError('Duplicate or out-of-split planned task')
            planned[t]=i
    if len(planned)!=(500 if a.split=='development' else 828):raise ValueError('Unexpected planned count')
    candidates=defaultdict(list);audit=[];warnings=[]
    for pred in sorted(a.runs.glob('*/predictions.jsonl')):
        m=read(pred.parent/'manifest.json')
        if m['version']!=a.version or m['split']!=a.split :raise ValueError(f'Run manifest version/split mismatch: {pred}')
        hash_match=m['dataset_sha256']==digest
        logsfile=pred.parent/'execution_details.jsonl'; logs={str(x['n8n_execution_id']):x for x in lines(logsfile) if x.get('n8n_execution_id')} if logsfile.exists() else {}
        for r in lines(pred):
            t=r['task_id']; entry={'task_id':t,'source':str(pred),'started_at':r.get('started_at'),'status':r.get('status'),'decision':'','recorded_hash':m['dataset_sha256'],'current_hash':digest,'input_validation':'hash_match' if hash_match else 'pending'};audit.append(entry)
            if t not in tasks or t not in m['task_ids']:raise ValueError(f'Unexpected task {t} in {pred}')
            if t not in planned:entry['decision']='outside_selected_batches';continue
            if r.get('version',a.version)!=a.version or r.get('split',a.split)!=a.split:raise ValueError('Record version/split mismatch')
            if not hash_match:
                original=r.get('input'); fields_to_check=('task_id','question','pre_text','post_text','table')
                if not isinstance(original,dict) or any(f not in original or f not in tasks[t] for f in fields_to_check):
                    entry.update(decision='excluded_unverified_input',input_validation='unverified');continue
                if any(original[f]!=tasks[t][f] for f in fields_to_check):
                    entry.update(decision='excluded_changed_input',input_validation='different');continue
                entry['input_validation']='exact_content_match'
            dt=stamp(r['started_at']);cfg=r.get('model_config') or m.get('model_config') or {};rev=cfg.get('workflow_revision')
            if freeze and dt<freeze or a.revision and rev and rev!=a.revision:entry['decision']='ineligible_configuration_or_date';continue
            if not a.revision or not rev:
                if not a.accept_unverified:raise ValueError(f'Unverified revision: {pred}')
                warnings.append(f'Configuration attested: {t}')
            log=logs.get(str(r.get('n8n_execution_id')));e=(log or {}).get('execution') or {};status=e.get('status')
            if log and log['task_id']!=t:raise ValueError('Execution log task mismatch')
            completed=r['status'] in ('valid_output','invalid_output','recovered_output')
            if status and status!='success':completed=False
            elif completed and not status:
                if not a.accept_unverified or not (200<=int(r.get('http_status') or 0)<300):raise ValueError(f'Completion unverified: {t}')
                warnings.append(f'HTTP completion attested: {t}')
            if not completed:r=dict(r,status='execution_failure')
            candidates[t].append((dt,completed,r,log,entry))
    if not candidates:raise ValueError('No eligible runs found')
    selected=[];logs=[]
    for t,b in planned.items():
        opts=sorted(candidates[t],key=lambda x:x[0]);good=[x for x in opts if x[1]];pool=good or opts
        if pool:
            if len(pool)>1 and pool[0][0]==pool[1][0]:raise ValueError(f'Ambiguous first timestamp: {t}')
            chosen=pool[0];r=dict(chosen[2]);chosen[4]['decision']='retained_completed' if good else 'retained_failure'
            for x in opts:
                if x is not chosen:x[4]['decision']='excluded_duplicate' if x[1] else 'excluded_error'
            if chosen[3]:logs.append(chosen[3])
        else:r={'task_id':t,'status':'not_attempted'};audit.append({'task_id':t,'decision':'missing'})
        r.update(version=a.version,split=a.split,batch_number=b);selected.append(r)
    a.out.mkdir(parents=True,exist_ok=False)
    for name,records in [('predictions.jsonl',selected),('execution_details.jsonl',logs)]:
        (a.out/name).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
    (a.out/'manifest.json').write_text(json.dumps(dict(version=a.version,split=a.split,dataset_sha256=digest,task_ids=list(planned)),indent=2))
    fields=['task_id','source','started_at','status','decision','recorded_hash','current_hash','input_validation']
    with (a.out/'consolidation_audit.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(audit)
    counts=Counter(x['decision'] for x in audit);summary=dict(expected=len(planned),**counts,verification_warnings=len(warnings),content_verified_attempts=sum(x.get('input_validation')=='exact_content_match' for x in audit));(a.out/'consolidation_summary.json').write_text(json.dumps(dict(summary=summary,warnings=warnings),indent=2))
    (a.out/'consolidation_audit.html').write_text('<!doctype html><meta charset=utf-8><title>FinQA consolidation</title><style>body{font:16px system-ui;max-width:800px;margin:60px auto;color:#17334c}td{padding:12px;border-bottom:1px solid #ddd}table{width:100%}</style><h1>FinQA consolidation audit</h1><p>'+html.escape(a.version+' / '+a.split)+'</p><table>'+''.join(f'<tr><td>{html.escape(k.replace("_"," "))}</td><td>{v}</td></tr>' for k,v in summary.items())+'</table><p>See CSV for individual selection decisions and JSON for verification warnings.</p>',encoding='utf-8')
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
