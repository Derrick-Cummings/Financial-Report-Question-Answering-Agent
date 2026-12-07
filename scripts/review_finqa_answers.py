"""Local, single-reviewer FinQA dashboard. Python standard library only."""
import argparse, csv, io, json, secrets, os, tempfile, webbrowser
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from html import escape
from urllib.parse import parse_qs
from summarize_finqa_scores import load_scores, outcomes, summarize, read_rows, write_html

FIELDS=['version','task_id','predicted_answer','expected_display','expected_execution','manual_review_decision','manual_review_notes']
def atomic_csv(path, rows, fields):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8-sig',newline='',dir=path.parent,delete=False) as f:
        temp=f.name; w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
    try: os.replace(temp,path)
    finally:
        if os.path.exists(temp): os.unlink(temp)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('scores'); p.add_argument('--reviews',required=True,help='Writable review CSV, one version per file'); p.add_argument('--seed-reviews',help='Optional existing combined human review CSV'); p.add_argument('--port',type=int,default=8765); p.add_argument('--no-browser',action='store_true'); a=p.parse_args()
    source=Path(a.scores).resolve(); review=Path(a.reviews).resolve(); merged=review.with_name(review.stem+'_scored.csv')
    if len({source,review,merged})!=3: raise ValueError('Input and output paths must differ')
    version,rows=load_scores(source); auto,_=outcomes(rows); eligible={r['task_id']:r for r in rows if auto[r['task_id']]=='unresolved'}
    decisions={}; token=secrets.token_urlsafe(32)
    def import_reviews(path):
        outcomes(rows,path)
        for r in read_rows(path):
            if r['version'].lower()==version and r['task_id'] in eligible and (r['manual_review_decision'].strip() or r.get('manual_review_notes','')):
                decisions[r['task_id']]=(r['manual_review_decision'].strip().upper(),r.get('manual_review_notes',''))
    if review.exists(): import_reviews(review)
    elif a.seed_reviews: import_reviews(a.seed_reviews)
    def save():
        rr=[{**{k:r[k] for k in FIELDS[:5]},'manual_review_decision':decisions.get(t,('',''))[0],'manual_review_notes':decisions.get(t,('',''))[1]} for t,r in eligible.items()]
        # Header-only review files are unnecessary when there are no eligible rows.
        if rr: atomic_csv(review,rr,FIELDS)
        result=[{**r,'manual_review_decision':decisions.get(r['task_id'],('',''))[0],'manual_review_notes':decisions.get(r['task_id'],('',''))[1],'effective_final_answer_match':('TRUE' if decisions[r['task_id']][0]=='CORRECT' else 'FALSE') if decisions.get(r['task_id'],('',''))[0] else r['final_answer_match']} for r in rows]
        atomic_csv(merged,result,list(result[0]))
    save()
    def metrics(): return summarize(rows,review if eligible else None)
    def page():
        m=metrics(); esc=lambda x:escape(str(x),quote=True)
        cards=''.join(f'<article><small>{label}</small><strong data-metric="{esc(label)}">{esc(value)}</strong></article>' for label,value in [('Automated accuracy',f'{m["automated_accuracy_pct"]:.1f}%'),('Adjudicated accuracy',f'{m["adjudicated_accuracy_pct"]:.1f}%'),('Calculator accuracy',f'{m["calculator_pct"]:.1f}%'),('Unresolved (remaining)',m['adjudicated_unresolved']),('Format compliance',f'{m["format_pct"]:.1f}%'),('Average runtime',f'{m["average_runtime_seconds"]:.2f} s' if m['average_runtime_seconds'] is not None else 'N/A'),('Average input tokens',f'{m["average_input_tokens"]:,.0f}' if m['average_input_tokens'] is not None else 'N/A'),('Average output tokens',f'{m["average_output_tokens"]:,.0f}' if m['average_output_tokens'] is not None else 'N/A')])
        items=[]
        for t,r in eligible.items():
            d,n=decisions.get(t,('','')); options=''.join(f'<option value="{v}" {"selected" if d==v else ""}>{label}</option>' for v,label in [('','Unresolved'),('CORRECT','Correct'),('INCORRECT','Incorrect')]); details=''.join(f'<p><b>{label}</b><br>{esc(r.get(k,""))}</p>' for label,k in [('Evidence used (agent reported)','evidence_used'),('Arithmetic expression','arithmetic_expression'),('Reference program','reference_program')]); items.append(f'<section class="item" data-done="{bool(d)}"><small>{esc(t)}</small><h3>{esc(r.get("question",""))}</h3><div class="answers"><div><small>Predicted answer</small><p>{esc(r["predicted_answer"])}</p></div><div><small>Expected display / execution</small><p>{esc(r["expected_display"])} / {esc(r["expected_execution"])}</p></div></div><details><summary>View supporting details</summary>{details}</details><form method="post" action="/save"><input type="hidden" name="token" value="{token}"><input type="hidden" name="task" value="{esc(t)}"><label>Decision <select name="decision">{options}</select></label><label>Notes <textarea name="notes" maxlength="4000">{esc(n)}</textarea></label><button type="submit">Save decision</button> <span class="save-status" role="status"></span></form></section>')
        warning=f'{m["unexpected_policy_rows"]} unexpected policy rows; diagnostics provisional. ' if m['unexpected_policy_rows'] else ''
        return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>FinQA review</title><style>body{{font:16px/1.5 system-ui;background:#f1f5f9;color:#173047;margin:0}}main{{max-width:1100px;margin:auto;padding:28px}}header{{background:#142d46;color:white;padding:25px;border-radius:15px}}.grid,.answers{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}}article,section{{background:white;border:1px solid #dce4ec;border-radius:12px;padding:20px;margin-top:14px}}strong{{display:block;font-size:29px}}small{{color:#526579}}header small{{color:#d1e1ee}}textarea,select,input{{font:inherit;padding:8px;border:1px solid #aab9c8;border-radius:6px}}textarea{{width:95%;display:block}}label{{display:block;margin:10px 0}}button{{background:#087f8c;color:white;border:0;border-radius:6px;padding:10px 18px;cursor:pointer}}p{{white-space:pre-wrap;overflow-wrap:anywhere}}.answers div{{background:#edf3f7;padding:12px;border-radius:8px}}summary{{cursor:pointer}}</style><main><header><small>FINQA / EVALUATION</small><h1>{version.upper()} review workspace</h1><p id="progress">{len(rows)} questions · 74% benchmark · {sum(bool(v[0]) for v in decisions.values())}/{len(eligible)} reviewed</p></header><div class="grid">{cards}</div><p>{esc(warning)}Token coverage: input {m['input_tokens_records']}/{len(rows)}, output {m['output_tokens_records']}/{len(rows)}. Automated scores remain unchanged. Invalid outputs are not eligible for review.</p><h2>Human review</h2><p>Only originally unresolved valid answers appear here. Decisions autosave when changed; notes autosave after a short pause. No page reload is needed. Consult original report evidence if the references conflict.</p><div style="position:sticky;top:0;background:#f1f5f9;padding:10px;z-index:2"><button type="button" id="saveAll">Save all changes</button> <span id="globalStatus" role="status">All changes saved</span></div><label><input id="hide" type="checkbox" onchange="filterRows()"> Hide completed reviews</label><input id="search" placeholder="Search question or task ID" oninput="filterRows()">{''.join(items) or '<p>No eligible unresolved answers.</p>'}<p>Saved locally: {esc(review.name)} and {esc(merged.name)}. Commit and push manually if authorized.</p></main><script>
function filterRows(){{let q=document.getElementById('search').value.toLowerCase(),h=document.getElementById('hide').checked;document.querySelectorAll('.item').forEach(e=>e.hidden=(h&&e.dataset.done==='True')||!e.textContent.toLowerCase().includes(q));}}
const pending=new Map(), timers=new Map(); let queue=Promise.resolve(), active=0;
const globalStatus=document.getElementById('globalStatus');
function status(){{globalStatus.textContent=active?'Saving…':pending.size?'Unsaved changes — Save all to retry or finish':'All changes saved';}}
function mark(f){{pending.set(f,new URLSearchParams(new FormData(f)).toString()); f.querySelector('.save-status').textContent='Unsaved';status();}}
function submit(f){{clearTimeout(timers.get(f));if(!pending.has(f))return queue;const body=pending.get(f);active++;status();queue=queue.then(async()=>{{try{{const res=await fetch('/save',{{method:'POST',headers:{{'Content-Type':'application/x-www-form-urlencoded','Accept':'application/json'}},body}});if(!res.ok)throw Error(await res.text());const m=await res.json();if(pending.get(f)===body){{pending.delete(f);f.querySelector('.save-status').textContent='Saved';}}f.closest('.item').dataset.done=m.done?'True':'False';document.querySelector('[data-metric="Adjudicated accuracy"]').textContent=m.accuracy;document.querySelector('[data-metric="Unresolved (remaining)"]').textContent=m.remaining;document.getElementById('progress').textContent=m.progress;}}catch(e){{f.querySelector('.save-status').textContent='Save failed — retry (close CSVs in Excel if open)';}}finally{{active--;status();}}}});return queue;}}
document.querySelectorAll('.item form').forEach(f=>{{f.addEventListener('submit',e=>{{e.preventDefault();mark(f);submit(f);}});f.querySelector('select').addEventListener('change',()=>{{mark(f);submit(f);}});f.querySelector('textarea').addEventListener('input',()=>{{mark(f);clearTimeout(timers.get(f));timers.set(f,setTimeout(()=>submit(f),650));}});}});
document.getElementById('saveAll').addEventListener('click',()=>{{for(const f of pending.keys())submit(f);}});
window.addEventListener('beforeunload',e=>{{if(pending.size||active){{e.preventDefault();e.returnValue='';}}}});
</script></html>'''
    class Handler(BaseHTTPRequestHandler):
        def send(self,code,body):
            self.send_response(code); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(body.encode())
        def do_GET(self):
            if self.path!='/': return self.send(404,'Not found')
            self.send(200,page())
        def do_POST(self):
            if self.path!='/save': return self.send(404,'Not found')
            try:
                size=int(self.headers.get('Content-Length','0')); assert 0<size<30000
                data=parse_qs(self.rfile.read(size).decode(),keep_blank_values=True); get=lambda k:data[k][0]
                t,d,n=get('task'),get('decision'),get('notes'); assert secrets.compare_digest(get('token'),token) and t in eligible and d in ('','CORRECT','INCORRECT') and len(n)<=4000
            except (ValueError,KeyError,AssertionError): return self.send(400,'Invalid review request')
            old=decisions.copy()
            if d or n: decisions[t]=(d,n)
            else: decisions.pop(t,None)
            try: save()
            except OSError:
                decisions.clear(); decisions.update(old); return self.send(500,'Save failed. Close CSV files in Excel and retry; verify both output files.')
            if 'application/json' in self.headers.get('Accept',''):
                m=metrics(); body=json.dumps({'done':bool(d),'accuracy':f'{m["adjudicated_accuracy_pct"]:.1f}%','remaining':m['adjudicated_unresolved'],'progress':f'{len(rows)} questions · 74% benchmark · {sum(bool(v[0]) for v in decisions.values())}/{len(eligible)} reviewed'})
                self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(body.encode()); return
            self.send_response(303); self.send_header('Location','/'); self.end_headers()
    server=HTTPServer(('127.0.0.1',a.port),Handler); url=f'http://127.0.0.1:{a.port}/'; print(f'Open {url} — Ctrl+C to stop. Reviews: {review}')
    if not a.no_browser: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
if __name__=='__main__': main()
