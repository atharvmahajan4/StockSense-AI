"""Execute from StockSense with python validate_india.py DIRECTORY_WITH_WORKBOOKS"""
import json,sys,hashlib,statistics
from pathlib import Path
from openpyxl import load_workbook
from intelligence import predict
from collections import Counter
def score(rows):
    actual=sum(y for y,p,b in rows)
    errors=[sum(abs(r[i]-r[0]) for r in rows) for i in (1,2)]
    by=zip(*rows)
    return dict(n=len(rows),actual=actual,wape=[round(100*x/actual,3) for x in errors],mae=[round(x/len(rows),3) for x in errors],wins=sum(abs(p-y)<abs(b-y) for y,p,b in rows),ties=sum(abs(p-y)==abs(b-y) for y,p,b in rows))
def audit(path,store):
    w=load_workbook(path,read_only=True,data_only=True)
    periods=[]
    start,col=(6,4) if store=='Jain' else (8,6)
    problems=0
    for sheet in w.worksheets[start:]:
        rows=[r for r in sheet.values if len(r)>col and r[0]][1:]
        names=[' '.join(r[0].split()) for r in rows]
        assert len(names)==len(set(names))==(27 if store=='Jain' else 31)
        assert all(isinstance(r[col],(int,float)) and r[col]>=0 for r in rows)
        problems+=sum(r[col-1]-r[col]!=r[col+1] for r in rows)
        periods.append(dict(zip(names,[r[col] for r in rows])))
    assert len(periods)==12 and all(p.keys()==periods[0].keys() for p in periods)
    series={k:[p[k] for p in periods] for k in periods[0]}
    records=[]; windows=[]; upgraded=[]; selected=Counter()
    for i in range(4,12):
        past={k:v[:i] for k,v in series.items()}
        out=predict(past,legacy=True)
        new=predict(past)
        if i>=9:
            upgraded.extend((v[i],new[k]['forecast'],out[k]['forecast']) for k,v in series.items())
            selected.update(r['method'] for r in new.values())
        rows=[(v[i],out[k]['forecast'],v[i-1]) for k,v in series.items()]
        assert all(x[1] is not None for x in rows)
        windows.append(score(rows));records.extend(rows)
    # Audit predicts period 12 using periods 1–11. Check invariance to the hidden target.
    audit=predict(series,legacy=True)
    masked=predict({k:v[:-1]+[0] for k,v in series.items()},legacy=True)
    assert all(audit[k]['audit']['predicted']==masked[k]['audit']['predicted'] and audit[k]['method']==masked[k]['method'] for k in series)
    ml=score([(v[-1],audit[k]['audit']['predicted'],v[-2]) for k,v in series.items()])
    return dict(upgrade=score(upgraded),selected=dict(selected),store=store,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),items=len(series),stock_mismatches=problems,sold=sum(map(sum,series.values())),rolling=score(records),windows=windows,shadow=ml,methods=dict(Counter(x['method'] for x in audit.values())))
if __name__=='__main__':
    results=[audit(Path(sys.argv[1])/(s+'.xlsx'),s) for s in ['Jain','Mukesh']]
    print(json.dumps(results,indent=1))
    Path('india.json').write_text(json.dumps(results))
