"""Summarize scored FinQA CSVs without invoking n8n. Standard library only."""
import argparse, csv, math
from pathlib import Path


def read_rows(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    if not rows or any(None in r or None in r.values() for r in rows):
        raise ValueError(f'Empty or malformed CSV: {path}')
    return rows


def boolean(value):
    s = str(value or '').strip().lower()
    if s in ('true', '1', 'correct'): return True
    if s in ('false', '0', 'incorrect'): return False
    if s == '': return None
    raise ValueError(f'Unexpected Boolean value: {value!r}')


def load_scores(path):
    rows = read_rows(path)
    required = {'task_id','version','execution_status','calculator_match','final_answer_match','format_compliance','review_required','runtime_seconds','scoring_policy_version'}
    if not required <= rows[0].keys(): raise ValueError(f'Missing columns: {required - rows[0].keys()}')
    versions = {r['version'].strip().lower() for r in rows}
    if len(versions)!=1 or not versions <= {'v1','v2'}: raise ValueError('Expected one workflow version')
    ids = [r['task_id'] for r in rows]
    if not all(ids) or len(set(ids)) != len(ids): raise ValueError('Missing or duplicate task IDs')
    return versions.pop(), rows


def outcomes(rows, review_path=None):
    version = rows[0]['version'].lower()
    auto = {r['task_id']: ('invalid' if r['execution_status'] not in ('valid_output','recovered_output') else {True:'correct',False:'incorrect',None:'unresolved'}[boolean(r['final_answer_match'])]) for r in rows}
    final = auto.copy()
    if review_path:
        seen = set()
        for r in read_rows(review_path):
            if r['version'].lower() != version: continue
            decision = boolean(r['manual_review_decision'])
            if decision is None: continue
            tid = r['task_id']
            if tid in seen or auto.get(tid) != 'unresolved': raise ValueError(f'Duplicate or ineligible review: {tid}')
            original = next(x for x in rows if x['task_id']==tid)
            for field in ('predicted_answer','expected_display','expected_execution'):
                if r[field] != original[field]: raise ValueError(f'Review source mismatch: {tid} {field}')
            seen.add(tid)
            final[tid] = 'correct' if decision else 'incorrect'
    return auto, final


def summarize(rows, review_path=None):
    auto, final = outcomes(rows, review_path)
    n = len(rows)
    m = {'questions':n}
    for prefix, states in [('automated',auto),('adjudicated',final)]:
        for status in ('correct','incorrect','unresolved','invalid'):
            m[f'{prefix}_{status}'] = list(states.values()).count(status)
        m[f'{prefix}_accuracy_pct'] = 100*m[f'{prefix}_correct']/n
    for name, col in [('calculator','calculator_match'),('format','format_compliance'),('manual_review','review_required')]:
        values = [boolean(r[col]) for r in rows]
        for label, value in [('true',True),('false',False),('unknown',None)]: m[f'{name}_{label}'] = values.count(value)
        m[f'{name}_pct'] = 100*values.count(True)/n
    m['calculator_accuracy_determinate_pct'] = 100*m['calculator_true']/(n-m['calculator_unknown']) if n>m['calculator_unknown'] else None
    times=[]
    for r in rows:
        if r['runtime_seconds'].strip():
            t=float(r['runtime_seconds']);
            if not math.isfinite(t) or t<0: raise ValueError('Invalid runtime')
            times.append(t)
    m['runtime_records']=len(times)
    m['total_recorded_runtime_seconds']=sum(times) if times else None
    m['average_runtime_seconds']=sum(times)/len(times) if times else None
    m['automated_unresolved_pct']=100*m['automated_unresolved']/n
    m['adjudicated_unresolved_pct']=100*m['adjudicated_unresolved']/n
    m['benchmark_gap_automated_pp']=m['automated_accuracy_pct']-74
    m['benchmark_gap_adjudicated_pp']=m['adjudicated_accuracy_pct']-74
    m['unexpected_policy_rows']=sum(r['scoring_policy_version']!='project-v2.0' for r in rows)
    for field in ('input_tokens','output_tokens'):
        values=[]
        for r in rows:
            if r['scoring_policy_version'] != 'project-v2.0': continue
            try: v=float(r.get(field,'') or 'nan')
            except ValueError: continue
            if math.isfinite(v) and v>=0 and v.is_integer(): values.append(v)
        m[field+'_records']=len(values)
        m['average_'+field]=sum(values)/len(values) if values else None
    m['manual_review_applied']=bool(review_path)
    return m


def write_csv(path, rows):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def write_html(path, models, transitions=None, split=None):
    """Render a standalone individual report; calculations are unchanged."""
    from html import escape
    name,m=models[0]; n=m['questions']; color='#64748b' if name=='v1' else '#087f8c'
    title=f'{name.upper()} | {(split or "evaluation").title()} performance'
    def fmt(v,unit=''):
        return 'N/A' if v is None else f'{v:,.2f}'.rstrip('0').rstrip('.')+unit if isinstance(v,float) else f'{v:,}'+unit
    def gauge(stage):
        v=m[stage+'_accuracy_pct']; gap=v-74
        return f'<article><h2>{stage.title()} accuracy</h2><svg viewBox="0 0 200 125" role="img" aria-label="{v:.2f}% accuracy"><path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="#e4ebf0" stroke-width="15"/><path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="{color}" stroke-width="15" pathLength="100" stroke-dasharray="{v} 100"/><line x1="{100-69*math.cos(.74*math.pi)}" y1="{100-69*math.sin(.74*math.pi)}" x2="{100-92*math.cos(.74*math.pi)}" y2="{100-92*math.sin(.74*math.pi)}" stroke="#c58a25" stroke-width="3"/><text x="100" y="88" text-anchor="middle" font-size="30" font-weight="700" fill="#172b43">{fmt(v,"%")}</text><text x="100" y="116" text-anchor="middle" font-size="11" fill="#526579">74% benchmark</text></svg><p>{gap:+.2f} percentage points vs target · {m[stage+"_correct"]}/{n} correct</p></article>'
    def donut(stage):
        offset=0; arcs=[]; legend=[]
        for k,c in zip(('correct','incorrect','unresolved','invalid'),('#087f8c','#c65c62','#d9a33c','#64748b')):
            v=m[stage+'_'+k]
            if v: arcs.append(f'<circle cx="75" cy="75" r="55" fill="none" stroke="{c}" stroke-width="20" pathLength="{n}" stroke-dasharray="{v} {n-v}" stroke-dashoffset="{-offset}" transform="rotate(-90 75 75)"/>')
            offset+=v; legend.append(f'<div class="legend"><span><i style="background:{c}"></i>{k.title()}</span><b>{v} · {100*v/n:.1f}%</b></div>')
        return f'<article><h2>{stage.title()} outcomes</h2><svg viewBox="0 0 150 150" role="img" aria-label="{stage} outcome distribution">{"".join(arcs)}<text x="75" y="73" text-anchor="middle" font-size="24" font-weight="700" fill="#172b43">{m[stage+"_correct"]}</text><text x="75" y="90" text-anchor="middle" font-size="10" fill="#526579">Correct / {n}</text></svg>{"".join(legend)}</article>'
    def bar(label,key):
        v=m[key]; return f'<div class="metric"><div class="legend"><span>{label}</span><b>{fmt(v,"%")}</b></div><div class="track"><div style="width:{v}%;background:{color}"></div></div></div>'
    def tile(label,key,unit,coverage):
        return f'<div class="tile"><small>{label}</small><strong>{fmt(m[key],unit)}</strong><small>{m[coverage]}/{n} records</small></div>'
    notes=f'{m["unexpected_policy_rows"]} unexpected scoring-policy rows; diagnostic metrics are provisional.' if m['unexpected_policy_rows'] else 'No unexpected scoring-policy labels detected.'
    css="""*{box-sizing:border-box}body{margin:0;background:#eef3f8;color:#172b43;font:15px/1.5 system-ui,sans-serif}main{max-width:1040px;margin:auto;padding:28px}header{background:#142d46;color:white;border-radius:16px;padding:26px;margin-bottom:18px}header p{color:#c7d9e6}h1{font-size:30px;margin:6px 0}h2{font-size:18px;margin:0 0 12px}p,small{color:#526579}p{margin:8px 0;font-size:13px}.eyebrow{font-size:12px;letter-spacing:2px;font-weight:700}.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:16px}article,section{background:white;border:1px solid #dce4ec;border-radius:14px;padding:22px;break-inside:avoid}section{margin-bottom:16px}article svg{display:block;width:100%;max-width:240px;margin:auto}article h2,article p{text-align:center}.legend{display:flex;justify-content:space-between;gap:8px;margin:7px 0}.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:8px}.track{height:18px;background:#e7edf2;border-radius:4px;overflow:hidden}.track div{height:100%}.metric{margin:16px 0}.tiles{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}.tile{border:1px solid #dce4ec;border-radius:8px;padding:14px}.tile strong,.tile small{display:block}.tile strong{font-size:26px}footer{display:flex;justify-content:space-between;align-items:center;color:#526579;font-size:12px;gap:12px}button{font:12px system-ui;background:transparent;color:#526579;border:1px solid #c4ced8;border-radius:5px;padding:5px 9px;cursor:pointer}@media(max-width:600px){main{padding:12px}.grid,.tiles{grid-template-columns:1fr}}@media print{body{background:white}main{padding:0}button{display:none}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}}"""
    page=f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>FinQA | {escape(title)}</title><style>{css}</style></head><body><main><header><div class="eyebrow">FINQA / EVALUATION</div><h1>{escape(title)}</h1><p>{n} questions · 74% accuracy benchmark · {"Manual reviews supplied" if m["manual_review_applied"] else "No manual reviews supplied"}</p></header><div class="grid">{gauge("automated")}{gauge("adjudicated")}</div><div class="grid">{donut("automated")}{donut("adjudicated")}</div><section><h2>Reliability</h2>{bar("Calculator accuracy","calculator_pct")}{bar("Format compliance","format_pct")}{bar("Flagged for review","manual_review_pct")}<p>Flags are automated diagnostics, not remaining unresolved answers.</p></section><section><h2>Resource consumption</h2><div class="tiles">{tile("Average runtime","average_runtime_seconds"," s","runtime_records")}{tile("Total recorded runtime","total_recorded_runtime_seconds"," s","runtime_records")}{tile("Average input tokens","average_input_tokens","","input_tokens_records")}{tile("Average output tokens","average_output_tokens","","output_tokens_records")}</div><p>Total recorded runtime is not elapsed batch time. Token averages exclude missing or invalid telemetry and unexpected scoring-policy rows.</p></section><section><h2>Evaluation notes</h2><p>{notes}</p><p>Accuracy and compliance use all {n} questions as denominator, including invalid outputs. Unknown scores are not counted as confirmed correct. Manual review does not change automated metrics.</p></section><footer>FinQA · Local evaluation report<button onclick="window.print()">Print / Save PDF</button></footer></main></body></html>'
    Path(path).write_text(page,encoding='utf-8')
    print(f'HTML report: {path}')

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('scores'); p.add_argument('--reviews'); p.add_argument('--split',choices=['development','holdout']); p.add_argument('--out',required=True); a=p.parse_args()
    version,rows=load_scores(a.scores); m=summarize(rows,a.reviews)
    write_csv(a.out,[{'version':version,**m}]);
    write_html(Path(a.out).with_suffix('.html'), [(version,m)], split=a.split or ('holdout' if 'holdout' in str(a.scores).lower() else 'development'))
    for k,v in m.items(): print(f'{k}: {v:.4f}' if isinstance(v,float) else f'{k}: {v}')
    if m['unexpected_policy_rows']: print('WARNING: unexpected scoring policy labels; diagnostic columns may be misaligned. Verify format and other diagnostics before reporting.')

if __name__=='__main__': main()
