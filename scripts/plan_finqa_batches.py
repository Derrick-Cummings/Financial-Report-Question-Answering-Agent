"""Create reproducible, report-group-stratified FinQA batch manifests (no API calls)."""
import argparse
import csv
import io
import json
import random
import zipfile
from collections import defaultdict, Counter
from pathlib import Path
from run_finqa_batch import load_tasks

ROOT = Path(__file__).resolve().parent.parent

def groups():
    with zipfile.ZipFile(ROOT / 'data/raw/finqa_dataset.zip') as z:
        names = [n for n in z.namelist() if Path(n).name == 'FinQA_Training_Report_Groups.csv']
        if len(names) != 1:
            raise ValueError('Expected exactly one report-group CSV in dataset ZIP')
        rows = csv.DictReader(io.StringIO(z.read(names[0]).decode('utf-8-sig')))
        mapping = {}
        for row in rows:
            tid, group = row['task_id'].strip(), row['report_group'].strip()
            if not tid or not group or tid in mapping:
                raise ValueError('Blank or duplicate report-group mapping: ' + tid)
            mapping[tid] = group
        return mapping

def allocate(counts, target, rng):
    """Largest-remainder proportional allocation with seeded tie breaking."""
    total = sum(counts.values())
    if not 0 <= target <= total:
        raise ValueError('Invalid allocation target')
    if not total:
        return dict.fromkeys(counts, 0)
    keys = sorted(counts)
    rng.shuffle(keys)
    quotas = {g: counts[g]*target//total for g in keys}
    keys.sort(key=lambda g: counts[g]*target % total, reverse=True)
    for g in keys[:target-sum(quotas.values())]:
        quotas[g] += 1
    return quotas

def plan(tasks, mapping, target, size, seed):
    rng = random.Random(seed)
    pools = defaultdict(list)
    for tid in sorted(tasks):
        if tid not in mapping:
            raise ValueError('Missing report group for ' + tid)
        pools[mapping[tid]].append(tid)
    counts = {g:len(v) for g,v in pools.items()}
    quotas = allocate(counts, target, rng)
    selected = {}
    for g in sorted(pools):
        rng.shuffle(pools[g])
        selected[g] = pools[g][:quotas[g]]
    batches = []
    remaining = target
    while remaining:
        n = min(size, remaining)
        q = allocate({g:len(v) for g,v in selected.items()}, n, rng)
        ids = []
        for g in sorted(selected):
            ids.extend(selected[g][:q[g]])
            del selected[g][:q[g]]
        rng.shuffle(ids)
        batches.append(ids)
        remaining -= n
    flat = [tid for b in batches for tid in b]
    if len(flat) != target or len(set(flat)) != target or not set(flat) <= set(tasks):
        raise ValueError('Plan failed uniqueness or coverage checks')
    return batches, counts, quotas

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--split', choices=['development','holdout'], default='development')
    p.add_argument('--batch-size', type=int, default=100)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--allow-holdout', action='store_true')
    a = p.parse_args()
    if a.batch_size < 1: p.error('Batch size must be positive')
    if a.split == 'holdout' and not a.allow_holdout: p.error('Holdout reserved for final evaluation; explicit --allow-holdout required')
    tasks, digest = load_tasks(ROOT / 'data/splits' / (a.split+'_tasks.json'))
    if not tasks: p.error('Empty dataset')
    mapping = groups()
    target = (len(tasks)+1)//2 if a.split == 'development' else len(tasks)
    batches, counts, quotas = plan(tasks,mapping,target,a.batch_size,a.seed)
    folder = ROOT / 'data' / 'batch_plans' / f'{a.split}_seed{a.seed}_size{a.batch_size}'
    folder.mkdir(parents=True, exist_ok=False)
    master = dict(split=a.split, dataset_sha256=digest, seed=a.seed, batch_size=a.batch_size,
                  total_tasks=len(tasks), selected_tasks=target, method='report_group_proportional_largest_remainder_v1',
                  group_counts=counts, group_selected=quotas, batches=[])
    for i, ids in enumerate(batches,1):
        name = f'batch_{i:03d}.json'
        record = dict(split=a.split,dataset_sha256=digest,seed=a.seed,batch_number=i,task_ids=ids,
                      group_counts=dict(Counter(mapping[t] for t in ids)))
        (folder/name).write_text(json.dumps(record,indent=2),encoding='utf-8')
        master['batches'].append(dict(file=name,task_ids=ids))
    (folder/'master_manifest.json').write_text(json.dumps(master,indent=2),encoding='utf-8')
    print(f'{a.split}: {target}/{len(tasks)} tasks ({target/len(tasks):.1%}), {len(batches)} batches, zero duplicate IDs')
    print(f'Report groups represented: {sum(v>0 for v in quotas.values())}/{len(counts)}')
    print(folder)

if __name__ == '__main__':
    main()
