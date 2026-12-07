"""Single entry point for the completed FinQA evaluation. Standard library only."""
import argparse, csv, html, pathlib, subprocess, sys, webbrowser
ROOT=pathlib.Path(__file__).resolve().parent
BASE=ROOT/'outputs/evaluation'
SETS={'v1':'v1_development','v2':'v2_development','holdout':'v2_holdout'}
def run(script,*args):
    subprocess.run([sys.executable,str(ROOT/'scripts'/script),*map(str,args)],cwd=ROOT,check=True)
def paths(key):
    d=BASE/SETS[key]; return d,d/'scored_results_v2.csv',d/'manual_reviews.csv'
def report():
    for key in SETS:
        d,s,r=paths(key); run('summarize_finqa_scores.py',s,'--reviews',r,'--split','holdout' if key=='holdout' else 'development','--out',d/'final_summary.csv')
    combined=BASE/'development_manual_reviews.csv'
    rows=[]
    for key in ('v1','v2'):
        with paths(key)[2].open(encoding='utf-8-sig',newline='') as f: rows.extend(csv.DictReader(f))
    if not rows: raise ValueError('No development reviews found')
    with combined.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    run('compare_finqa_versions.py',paths('v1')[1],paths('v2')[1],'--reviews',combined,'--out',BASE/'final_v1_v2_comparison.csv')
    dashboard()
def dashboard():
    import json, re
    tabs=[('Overview',None),('V1 Development',paths('v1')[0]/'final_summary.html'),('V2 Development',paths('v2')[0]/'final_summary.html'),('V1 vs V2',BASE/'final_v1_v2_comparison.html'),('Holdout',paths('holdout')[0]/'final_summary.html')]
    metrics=[]
    for key in SETS:
        with (paths(key)[0]/'final_summary.csv').open(encoding='utf-8-sig',newline='') as f: metrics.append(next(csv.DictReader(f)))
    esc=html.escape
    bars=[]
    for label,m in zip(('V1 Development','V2 Development','V2 Holdout'),metrics):
        a,b=(float(m[k]) for k in ('automated_accuracy_pct','adjudicated_accuracy_pct'))
        bars.append(f'<div class="bar-group"><div class="bar-label">{label}<small>{m["questions"]} questions</small></div><div class="tracks"><div class="track"><i style="width:{a}%"></i><b>{a:.2f}%</b></div><div class="track adjudicated"><i style="width:{b}%"></i><b>{b:.2f}%</b></div></div></div>')
    h=metrics[-1]; a=float(h['automated_accuracy_pct']); b=float(h['adjudicated_accuracy_pct'])
    overview=f'<div class="hero"><div><small>V2 HOLDOUT · AUTOMATED</small><strong>{a:.2f}%</strong><span>{a-74:+.2f} pp vs 74% benchmark</span></div><div><small>AFTER MANUAL REVIEW</small><strong>{b:.2f}%</strong><span>{b-74:+.2f} pp vs benchmark</span></div></div><article><h2>Accuracy across evaluations</h2><div class="legend"><span>● Automated</span><span>● Adjudicated</span><span>┊ 74% benchmark</span></div>{"".join(bars)}</article><p class="note">Selected workflow: V2 · Reduced dependence on manual evaluation.</p>'
    external=[]
    for p in sorted((ROOT/'outputs/external').glob('*/final_summary.html')):
        try:
            m=json.loads((p.parent/'manifest.json').read_text(encoding='utf-8-sig'))
            if m.get('evaluation_type')=='external': external.append((p.parent.name,p))
        except (OSError,ValueError): continue
    def frame(name,path):
        src=path.read_text(encoding='utf-8')
        css='<style>@media screen{body header{display:none!important}body main{padding-top:8px!important}body{background:transparent!important}body footer button{display:none!important}}@media print{body header{display:block!important}}</style>'
        src=re.sub(r'</head>',lambda _:css+'</head>',src,count=1,flags=re.I) if re.search(r'</head>',src,re.I) else css+src
        return f'<iframe title="{esc(name,quote=True)}" srcdoc="{esc(src,quote=True)}"></iframe>'
    buttons=''.join(f'<button data-tab="{i}">{esc(n)}</button>' for i,(n,_) in enumerate(tabs))+'<button data-tab="5">Independent</button><button data-tab="6">Review &amp; Data</button>'
    panels=''.join(f'<section id="p{i}" hidden>{frame(n,p)}</section>' for i,(n,p) in enumerate(tabs) if p)
    if external:
        opts=''.join(f'<option value="{i}">{esc(n)}</option>' for i,(n,p) in enumerate(external))
        ext=f'<label>Independent run <select id="external-select">{opts}</select></label>'+''.join(f'<div class="external-frame" data-run="{i}" {"hidden" if i else ""}>{frame(n,p)}</div>' for i,(n,p) in enumerate(external))
    else: ext='<article><h2>Independent evaluations</h2><p>No independent reports yet. Run the external evaluation and generate its report to add it here.</p><code>py finqa.py external report "outputs/external/professor_test"</code></article>'
    evidence=''.join(f'<li>{esc(n)}: <a href="{esc((p.parent/"scored_results_v2.csv").relative_to(ROOT).as_posix(),quote=True)}">scores</a> · <a href="{esc((p.parent/"manual_reviews.csv").relative_to(ROOT).as_posix(),quote=True)}">reviews</a></li>' for n,p in [(n,p) for n,p in tabs if p and n!='V1 vs V2']+external)
    page='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>FinQA | Evaluation Dashboard</title><style>*{box-sizing:border-box}body{margin:0;background:#f4f7fa;color:#172b43;font:15px system-ui}main{max-width:1120px;margin:auto;padding:22px}header{display:flex;align-items:center;justify-content:space-between;padding:0 0 16px}h1{font-size:21px;margin:0}small{display:block;color:#64748b;font-size:12px}nav{display:flex;gap:3px;overflow-x:auto;background:#e5edf3;padding:5px;border-radius:8px;margin-bottom:24px}button,select{font:13px system-ui;border:1px solid #c8d5df;border-radius:5px;background:white;color:#172b43;padding:8px 12px;cursor:pointer}nav button{white-space:nowrap;border:0;background:transparent}nav button.active{background:#087f8c;color:white}button:focus-visible{outline:2px solid #087f8c;outline-offset:2px}.hero{display:grid;grid-template-columns:1fr 1fr;gap:40px;padding:24px 28px 32px}.hero strong{display:block;font-size:clamp(32px,5vw,52px);font-weight:650;letter-spacing:-2px;margin:8px 0;color:#087f8c}.hero span,.note{color:#526579;font-size:13px}article{background:white;border:1px solid #dce4ec;border-radius:12px;padding:26px}h2{font-size:17px;margin:0 0 20px}.legend{display:flex;flex-wrap:wrap;gap:18px;font-size:12px;color:#64748b;margin-bottom:24px}.legend span:nth-child(2){color:#087f8c}.bar-group{display:grid;grid-template-columns:150px 1fr;gap:16px;margin:22px 0;align-items:center}.bar-label{font-weight:600}.tracks{display:grid;gap:8px}.track{height:24px;background:#edf2f6;position:relative;border-radius:4px;margin-right:65px}.track:after{content:'';position:absolute;left:74%;height:100%;border-left:1px dashed #9b762f}.track i{display:block;height:100%;background:#64748b;border-radius:4px}.track.adjudicated i{background:#087f8c}.track b{position:absolute;left:calc(100% + 8px);top:3px;font-size:12px;font-variant-numeric:tabular-nums}.note{padding:12px 0}iframe{width:100%;border:0;display:block;min-height:400px}footer{display:flex;justify-content:space-between;align-items:center;margin-top:20px;color:#64748b;font-size:12px}a{color:#087f8c}li{margin:12px 0}[hidden]{display:none!important}@media(max-width:550px){main{padding:12px}.hero{gap:16px;padding:12px 0 24px}.bar-group{grid-template-columns:1fr;gap:6px}article{padding:16px}}@media print{nav,footer{display:none}body{background:white}main{padding:0}}</style></head><body><main><header><div><h1>FinQA | Evaluation Dashboard</h1><small>Financial Report Question Answering Agent</small></div></header><nav aria-label="Evaluation reports">'''+buttons+'</nav><section id="p0">'+overview+'</section>'+panels+'<section id="p5" hidden>'+ext+'</section><section id="p6" hidden><article><h2>Review &amp; data</h2><ul>'+evidence+'</ul><p>Use the local Python review commands in README.md to save decisions.</p></article></section><footer><span>FinQA · Evaluation results</span><button id="print">Print selected report</button></footer></main>'+'''<script>const buttons=[...document.querySelectorAll('[data-tab]')];let active=0;function resize(f){try{f.style.height=Math.max(400,f.contentDocument.documentElement.scrollHeight,f.contentDocument.body.scrollHeight)+8+'px'}catch(e){}}function visibleFrame(){return [...document.querySelectorAll('iframe')].find(f=>f.getClientRects().length)}function show(i){active=Number(i);buttons.forEach(b=>{let on=Number(b.dataset.tab)===active;b.classList.toggle('active',on);b.setAttribute('aria-pressed',on)});document.querySelectorAll('main>section').forEach(s=>s.hidden=s.id!=='p'+active);let f=visibleFrame();if(f)resize(f)}document.querySelectorAll('iframe').forEach(f=>{f.addEventListener('load',()=>{if(f.getClientRects().length)resize(f);try{new ResizeObserver(()=>{if(f.getClientRects().length)resize(f)}).observe(f.contentDocument.body)}catch(e){}})});buttons.forEach(b=>b.onclick=()=>show(b.dataset.tab));document.getElementById('external-select')?.addEventListener('change',e=>{document.querySelectorAll('.external-frame').forEach(d=>d.hidden=d.dataset.run!==e.target.value);let f=visibleFrame();if(f)resize(f)});document.getElementById('print').onclick=()=>{let f=visibleFrame();if(f){f.contentWindow.focus();f.contentWindow.print()}else window.print()};window.addEventListener('resize',()=>{let f=visibleFrame();if(f)resize(f)});show(0)</script></body></html>'''
    (ROOT/'FINAL_REPORT.html').write_text(page,encoding='utf-8')
def main():
    if len(sys.argv)>1 and sys.argv[1]=="external":
        run("evaluate_external.py",*sys.argv[2:])
        if len(sys.argv)>2 and sys.argv[2]=="report": dashboard()
        return
    p=argparse.ArgumentParser(); p.add_argument('action',nargs='?',default='open',choices=['open','report','review']); p.add_argument('dataset',nargs='?',choices=SETS); a=p.parse_args()
    if a.action=='review':
        if not a.dataset: p.error('Choose v1, v2 or holdout')
        d,s,r=paths(a.dataset); run('review_finqa_answers.py',s,'--reviews',r); return
    if a.action=='report' or not (ROOT/'FINAL_REPORT.html').exists(): report()
    else: dashboard()
    webbrowser.open((ROOT/'FINAL_REPORT.html').as_uri())
if __name__=='__main__': main()
