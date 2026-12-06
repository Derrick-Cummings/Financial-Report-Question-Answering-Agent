"""Fetch actual n8n execution records locally; never send gold or modify workflows."""
import argparse
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote, urlencode, urlsplit
from urllib.error import HTTPError


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('predictions', type=Path)
    a = p.parse_args()
    base = os.environ.get('N8N_BASE_URL', '').rstrip('/')
    key = os.environ.get('N8N_API_KEY')
    if urlsplit(base).scheme != 'https' or not key:
        p.error('Set HTTPS N8N_BASE_URL and N8N_API_KEY')
    output = a.predictions.parent / 'execution_details.jsonl'
    with a.predictions.open(encoding='utf-8') as src, output.open('x', encoding='utf-8') as dst:
        for line in src:
            pred = json.loads(line)
            eid = pred.get('n8n_execution_id')
            row = dict(task_id=pred['task_id'], n8n_execution_id=eid, status='missing_execution_id')
            if eid:
                try:
                    url = base + '/api/v1/executions/' + quote(str(eid), safe='') + '?' + urlencode({'includeData':'true'})
                    req = Request(url, headers={'X-N8N-API-KEY':key, 'Accept':'application/json'})
                    with urlopen(req, timeout=60) as res:
                        row['execution'] = json.load(res)
                    row['status'] = 'retrieved'
                except HTTPError as e:
                    row['status'] = 'http_error'
                    row['http_status'] = e.code
                except Exception as e:
                    row['status'] = type(e).__name__
            dst.write(json.dumps(row, ensure_ascii=False)+'\n'); dst.flush()
            print(row['task_id'], row['status'])
            if row.get('http_status') in (401,403,429):
                break
    print(output)

if __name__ == '__main__':
    main()
