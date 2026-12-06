"""Offline FinQA project scorer, policy v2.0; no network calls."""
import argparse,csv,json,math,re,zipfile,hashlib
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent.parent
NUM=r'[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
PAT=re.compile(r'^\s*(?:about\s+|approximately\s+|around\s+)?\s*\$?\s*('+NUM+r')\s*(%|percent|percentage points?|basis points?|thousand|million|billion|trillion)?(?=\s|[.,;)]|$)',re.I)
def parse(v):
    if isinstance(v,bool) or v is None:return None
    s=str(v).strip().replace('−','-')
    if s.lower() in ('yes','no'):return (s.lower(),'text',0)
    if re.fullmatch(r'\(\s*\$?\s*'+NUM+r'\s*\)',s):s='-'+s[1:-1].strip().lstrip('$').strip()
    m=PAT.match(s)
    if not m:return None
    n=float(m[1].replace(',','')); unit=(m[2] or '').lower(); precision=10**(-len(m[1].split('.')[1])) if '.' in m[1] else 1
    if unit in ('%','percent') or unit.startswith('percentage point'):n/=100;precision/=100;unit='percent'
    elif unit.startswith('basis point'):n/=10000;precision/=10000;unit='percent'
    return n,unit,precision

def close(x,y,t=0):return abs(x-y)<=max(0.0000051,abs(y)*1e-6,t)
def compare(p,g,display,question,rounded=False):
    if p is None:return None,None,'unparsed'
    x,u,step=p
    if isinstance(g,str):return (x==g if u=='text' else None),None,'categorical' if u=='text' else 'categorical_review'
    if u=='text':return False,None,'type_mismatch'
    percent=bool(display and display[1]=='percent')
    if u=='percent' and not percent:return None,None,'percentage_unit_review'
    if percent and not u:return None,None,'bare_percentage_review'
    if u in ('thousand','million','billion','trillion'):
        # Gold uses report/question units, not necessarily base currency.
        explicit=re.findall(r'\bin\s+(?:\$\s*|millions? of dollars\s*|dollars\s+)?(thousands?|millions?|billions?|trillions?)\b',question.lower())
        if not explicit or explicit[-1].rstrip('s')!=u:return None,None,'scale_review'
    tol=step/2 if rounded else 0
    return close(x,g,tol),x-g,'rounded_numeric' if rounded else 'numeric'

# Conservative normalization: never choose a conversion because it matches gold.
SCALES={'thousand':1000,'million':1000000,'billion':1000000000,'trillion':1000000000000}
def scale_hint(text):
    hits=set(re.findall(r'\bin\s+(?:US\s*)?\$?\s*(thousand|million|billion|trillion)s?\b',text,re.I))
    return next(iter(hits)).lower() if len(hits)==1 else None

def evaluate_answer(pred,y,display_raw,task):
    q=task['question']; d=parse(display_raw); p=parse(pred)
    meta=dict(normalized_prediction=None,normalized_expected=y,predicted_unit=None,expected_unit=None,normalization_method=None,tolerance_applied=None,format_compliance=None,display_reference_match=None)
    if not p:return None,None,'unparsed',meta
    x,u,step=p; meta['predicted_unit']=u or 'bare'; meta['format_compliance']=bool(re.fullmatch(r'\s*(?:yes|no|'+NUM+r'\s*%?)\s*',str(pred),re.I))
    if isinstance(y,str):
        result=x==y.lower() if u=='text' else None
        meta.update(normalized_prediction=x,display_reference_match=(x==d[0]) if d and u=='text' else None)
        return result,None,'categorical',meta
    if u=='text':return False,None,'type_mismatch',meta
    # Accept simple suffixes, not competing answers or conditional explanations.
    m=PAT.match(str(pred).strip().replace('−','-')); tail=str(pred).strip()[m.end():].strip(' .') if m else ''
    if tail and not re.fullmatch(r'(?:increase|decrease|per share|dollars?|times|approximately|\(approximately\))',tail,re.I):
        return None,None,'ambiguous_prose_review',meta
    if tail.lower()=='decrease' and x>0:return None,None,'direction_review',meta
    pct=bool(re.search(r'\b(?:percent(?:age)?|basis points?)\b|%',q,re.I)) or bool(d and d[1]=='percent')
    if re.search(r'percentage points?|basis points?',q,re.I) or re.search(r'percentage points?|basis points?',str(pred),re.I):return None,None,'percentage_point_review',meta
    expected_scale=scale_hint(q)
    if not expected_scale:
        context=' '.join(str(task.get(k,'')) for k in ('pre_text','post_text','table'))
        expected_scale=scale_hint(context)
    meta['expected_unit']='percent' if pct else expected_scale or 'bare'
    if pct:
        if u=='percent':meta['normalization_method']='percent_to_ratio'
        elif not u:return None,None,'bare_percentage_review',meta
        else:return None,None,'unit_review',meta
    elif u=='percent':return None,None,'percentage_unit_review',meta
    elif u in SCALES:
        if not expected_scale:return None,None,'scale_review',meta
        x*=SCALES[u]/SCALES[expected_scale];meta['normalization_method']='financial_scale_conversion'
    else:meta['normalization_method']='identity'
    # Reference precision only when the display agrees with execution value.
    tol=0
    if d and isinstance(d[0],(int,float)) and d[1] in ('','percent') and close(d[0],y,d[2]/2):tol=d[2]/2
    requested=re.search(r'(?:to|rounded to)\s+(\d+)\s+decimal places?',q,re.I)
    if requested:tol=0.5*10**(-int(requested[1]))/(100 if pct else 1)
    meta.update(normalized_prediction=x,tolerance_applied=max(0.0000051,abs(y)*1e-6,tol))
    if d and isinstance(d[0],(int,float)) and d[1] in ('','percent'):meta['display_reference_match']=close(x,d[0],d[2]/2)
    return close(x,y,tol),x-y,'normalized_numeric',meta

def items(run,channel,source='data'):
    for group in run.get(source,{}).get(channel,[]):
        for item in group or []:
            if isinstance(item,dict):yield item.get('json',{})
def telemetry(e):
    if not e or e.get('status')!='success':return {}
    rd=e.get('data',{}).get('resultData',{}).get('runData',{})
    if not rd:return {}
    # V1 node names: 'calculator', 'Anthropic Chat Model'.
    # V2 node names: 'Solver Calculator' (+ 'Reviewer Calculator'), and one chat model per agent.
    extra={}
    if 'Solver Calculator' in rd or 'Solver Chat Model' in rd:
        all_solver_calls=rd.get('Solver Calculator',[])
        # Score the Solver's final attempt only (V2 may retry once); earlier attempts are kept as counts.
        run_of=lambda r: max([s.get('previousNodeRun',0) for s in (r.get('source') or []) if isinstance(s,dict)] or [0])
        last=max([run_of(r) for r in all_solver_calls] or [0])
        calls=[r for r in all_solver_calls if run_of(r)==last]
        per_agent={n:rd.get(n,[]) for n in ('Solver Chat Model','Reviewer Chat Model','Formatter Chat Model')}
        models=[r for runs in per_agent.values() for r in runs]
        extra=dict(solver_calculator_calls_all_attempts=len(all_solver_calls),reviewer_calculator_calls=len(rd.get('Reviewer Calculator',[])),solver_model_calls=len(per_agent['Solver Chat Model']),reviewer_model_calls=len(per_agent['Reviewer Chat Model']),formatter_model_calls=len(per_agent['Formatter Chat Model']))
    else:
        calls=rd.get('calculator',[]); models=rd.get('Anthropic Chat Model',[])
    usage=[j.get('tokenUsage') for r in models for j in items(r,'ai_languageModel')]
    complete=bool(models) and len(usage)==len(models) and all(isinstance(u,dict) and all(isinstance(u.get(k),int) for k in ('promptTokens','completionTokens')) for u in usage)
    return dict(calculator_calls=len(calls),calculator_invoked=bool(calls),calculator_inputs=json.dumps([j.get('input') for r in calls for j in items(r,'ai_tool','inputOverride')]),calculator_outputs=json.dumps([j.get('response') for r in calls for j in items(r,'ai_tool')]),model_calls=len(models),input_tokens=sum(u['promptTokens'] for u in usage) if complete else None,output_tokens=sum(u['completionTokens'] for u in usage) if complete else None,**extra)
def loadlines(p):return [json.loads(l) for l in p.read_text(encoding='utf-8-sig').splitlines() if l.strip()]
def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('predictions',type=Path,nargs='?');a.add_argument('--executions',type=Path);a.add_argument('--gold',type=Path);a.add_argument('--tasks',type=Path);a.add_argument('--split',choices=['development','holdout'],default='development');a.add_argument('--allow-holdout',action='store_true');a.add_argument('--out',type=Path);a=a.parse_args()
    if a.split=='holdout' and not a.allow_holdout:raise SystemExit('Holdout locked')
    if not a.predictions and not a.executions:raise SystemExit('Provide predictions or executions')
    tp=a.tasks or ROOT/'data/splits'/f'{a.split}_tasks.json'; tasks={t['task_id']:t for t in json.loads(tp.read_text(encoding='utf-8-sig'))}
    if a.gold: raw=a.gold.read_bytes()
    else:
        with zipfile.ZipFile(ROOT/'data/raw/finqa_dataset.zip') as z:raw=z.read(next(n for n in z.namelist() if Path(n).name=='train_gold.json'))
    gold=json.loads(raw); ex=a.executions or (a.predictions.parent/'execution_details.jsonl' if a.predictions else None); logs=loadlines(ex) if ex and ex.exists() else []; em={str(r['n8n_execution_id']):r for r in logs if r.get('n8n_execution_id') is not None}
    if a.predictions:
        manifest=json.loads((a.predictions.parent/'manifest.json').read_text()); assert manifest['split']==a.split and manifest['dataset_sha256'] in {hashlib.sha256(b).hexdigest() for b in (tp.read_bytes(), tp.read_bytes().replace(b'\r\n',b'\n'), tp.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))},'Manifest mismatch'; records=loadlines(a.predictions); planned=manifest['task_ids']
    else:
        records=[];planned=[]
        for l in logs:
            e=l.get('execution') or {}; rd=e.get('data',{}).get('resultData',{}).get('runData',{}); out=[j.get('output') for r in rd.get('Solver Agent',[]) for j in items(r,'main')]; res=out[-1] if out else None
            records.append(dict(task_id=l['task_id'],n8n_execution_id=l.get('n8n_execution_id'),response=res,status='recovered_output' if e.get('status')=='success' and isinstance(res,dict) and res.get('task_id')==l['task_id'] else 'execution_failure'));planned.append(l['task_id'])
    ids=[r['task_id'] for r in records]; assert len(ids)==len(set(ids)) and set(ids)<=set(planned)<=tasks.keys(),'Duplicate or out-of-split IDs'
    rows=[]
    for r in records:
        tid=r['task_id']; q=tasks[tid]['question']; g=gold[tid]; y=g['exe_ans']; d=parse(g['display_answer']); res=r.get('response') or {}; res=res if isinstance(res,dict) else {}; pred=res.get('final_answer'); p=parse(pred); c=parse(res.get('calculator_result')); ops=re.findall(r'(\w+)\(',g['reference_program']); log=em.get(str(r.get('n8n_execution_id')),{}); e=log.get('execution') if log.get('task_id')==tid else None
        conflict=bool(d and ((isinstance(y,str) and d[0]!=y) or (not isinstance(y,str) and (not isinstance(d[0],(int,float)) or not close(d[0],y,d[2]/2)))))
        valid=r['status'] in ('valid_output','recovered_output'); final,delta,reason=compare(p,y,d,q,True) if valid else (None,None,'execution_failure')
        meta={}
        if valid:final,delta,reason,meta=evaluate_answer(pred,y,g['display_answer'],tasks[tid])
        calc=None
        if valid and c and isinstance(y,(int,float)) and isinstance(c[0],(int,float)):
            calc=close(c[0],y)
            if not calc and d and d[1]=='percent' and p and p[1]=='percent' and close(c[0]/100,y):calc=True
        row=dict(task_id=tid,question=q,version=r.get('version'),batch_number=r.get('batch_number'),report_group=r.get('report_group'),execution_status=r['status'],n8n_execution_id=r.get('n8n_execution_id'),predicted_answer=pred,expected_display=g['display_answer'],expected_execution=y,reference_program=g['reference_program'],operations=';'.join(ops),reasoning_steps=len(ops),arithmetic_expression=res.get('arithmetic_expression'),calculator_result=res.get('calculator_result'),calculator_match=calc,final_answer_match=final,scoring_status=reason,gold_conflict=conflict,absolute_deviation=abs(delta) if delta is not None else None,relative_deviation=abs(delta/y) if delta is not None and y else None,review_required=conflict or final is None or final is False,evidence_used=res.get('evidence_used'),trace=res.get('trace'),runtime_seconds=r.get('runtime_seconds'))
        row.update(telemetry(e));row.update(meta)
        row.update(execution_reference_match=final,adjudicated_match=None,adjudication_reason=None,scoring_policy_version='project-v2.0',tool_reference_match=None,tool_reported_match=None,calculator_final_consistency=None)
        outputs=json.loads(row.get('calculator_outputs','[]'))
        # A single tool result is unambiguous; multiple calls require review.
        if len(outputs)==1:
            actual=parse(outputs[0])
            if actual and isinstance(actual[0],(int,float)) and c and isinstance(c[0],(int,float)):
                row['tool_reported_match']=close(actual[0],c[0])
                if isinstance(y,(int,float)):
                    row['tool_reference_match']=close(actual[0],y)
                    if not row['tool_reference_match'] and p and p[1]=='percent' and d and d[1]=='percent':row['tool_reference_match']=close(actual[0]/100,y)
        if c and isinstance(c[0],(int,float)) and meta.get('normalized_prediction') is not None and isinstance(meta['normalized_prediction'],(int,float)):
            cv=c[0]; nv=meta['normalized_prediction']; tol=meta.get('tolerance_applied') or 0
            if meta.get('expected_unit')=='percent' and p and p[1]=='percent':
                row['calculator_final_consistency']=close(cv,nv,tol) or close(cv/100,nv,tol)
            else:row['calculator_final_consistency']=close(cv,nv,tol)
        if conflict:row['review_required']=True
        rows.append(row)
    fields=list(dict.fromkeys(k for r in rows for k in r)); out=a.out or (a.predictions or a.executions).parent/'scored_results_v2.csv';out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('x',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    summary=dict(policy='project-v2.0',source='webhook_predictions' if a.predictions else 'recovered_solver_outputs',split=a.split,selected=len(planned),attempted=len(rows),not_attempted=len(planned)-len(rows),gold_sha256=hashlib.sha256(raw).hexdigest(),gold_conflicts=sum(r['gold_conflict'] for r in rows))
    for k in ('calculator_match','final_answer_match','format_compliance','tool_reference_match','tool_reported_match','calculator_final_consistency','calculator_invoked'):
        counts=Counter(str(r.get(k)) for r in rows);summary[k]=dict(counts);summary[k+'_confirmed_fraction']=counts['True']/len(planned) if planned else None
    summary['evaluation_metrics']={k+'_pct':round(v*100,2) if v is not None else None for k,v in list(summary.items()) if k.endswith('_confirmed_fraction')}
    out.with_suffix('.summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
