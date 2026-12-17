"""Reproduce the non-store retail test from UCI Online Retail, DOI 10.24432/C5BW33."""
from datetime import date,timedelta
from collections import Counter,defaultdict
from openpyxl import load_workbook
import json,sys,zipfile,io
from intelligence import predict
with zipfile.ZipFile(sys.argv[1]) as z:
    ws=load_workbook(io.BytesIO(z.read('Online Retail.xlsx')),read_only=True,data_only=True).active
    end=date(2011,12,8)
    counts=defaultdict(lambda:[0]*26)
    labels={}
    for invoice,sku,label,n,t,cost,buyer,country in ws.iter_rows(min_row=2,values_only=True):
        i=(end-t.date()).days
        if not (0<=i<182 and country=='United Kingdom' and n>0 and cost>0 and str(sku)[:1].isdigit() and not str(invoice).startswith('C')):continue
        sku=str(sku)
        counts[sku][25-i//7]+=n
        if i>=28 and label:labels[sku]=str(label)
keys=sorted((k for k,w in counts.items() if sum(v>0 for v in w[:22])>=18 and k in labels),key=lambda k:(-sum(counts[k][:22]),k))[:50]
data={k:counts[k] for k in keys}
answers=predict(data,legacy=True)
rows=[dict(sku=k,name=labels[k],weekly=data[k],**answers[k]) for k in keys]
metrics={}
for field in ['predicted','baseline']:
    errors=[x['audit'][field]-x['audit']['actual'] for x in rows]
    metrics[field]=dict(mae=sum(map(abs,errors))/len(rows),wape=sum(map(abs,errors))/sum(x['audit']['actual'] for x in rows))
print(metrics)
json.dump(dict(metrics=metrics,items=rows),open('benchmark.json','w'))
