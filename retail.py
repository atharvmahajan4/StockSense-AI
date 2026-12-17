import io,csv,json,base64,re,datetime as dt,zipfile,time,threading
from decimal import Decimal
from fastapi import HTTPException,Response

def valid(ok,msg):
    if not ok:raise HTTPException(400,msg)

def expiry(value):
    if not value:return None
    try:return dt.date.fromisoformat(str(value)).isoformat()
    except ValueError:raise HTTPException(400,'Use YYYY-MM-DD for expiry')

def decode(d):
    raw=d.get('data','')
    valid(isinstance(raw,str) and len(raw)<11_200_000,'Choose a file under 8 MB')
    try:return base64.b64decode(raw,validate=True)
    except Exception:raise HTTPException(400,'Invalid file')

def paise(v):
    n=Decimal(str(v))*100
    valid(n==int(n),'Use at most two decimal places')
    return int(n)

def read_rows(d):
    raw=decode(d)
    try:
        if d.get('xlsx'):
            import openpyxl
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                valid(sum(f.file_size for f in z.infolist())<25000000,'Workbook too large')
            w=openpyxl.load_workbook(io.BytesIO(raw),read_only=True)
            rows=w.active.iter_rows(values_only=True,max_col=7,max_row=1002)
        else: rows=csv.reader(io.StringIO(raw.decode('utf-8-sig')))
        valid([str(x).strip().lower() for x in next(rows)]==fields,'Use the inventory template headers')
        out=[]
        for i,row in enumerate(rows,2):
            if not any(row):continue
            valid(i<=1001,'Maximum 1000 rows')
            a,b,c,e,f,g,h=row
            if isinstance(h,dt.datetime):h=h.date()
            out.append(dict(name=str(a or '').strip(),cost=paise(b),price=paise(c),qty=int(str(e)),minimum=int(str(f)),barcode=str(g or '').strip(),expiry=expiry(h)))
        valid(out,'No rows found')
        return dict(rows=out)
    except HTTPException:raise
    except Exception:raise HTTPException(400,'Invalid file or row. Use the template and check values.')

fields=['name','cost','price','qty','minimum','barcode','expiry']
def payments(contacts,entries):
    from collections import defaultdict,deque
    names={r['id']:r['name'] for r in contacts}
    pending=defaultdict(deque)
    out={}
    for r in sorted(entries,key=lambda e:e['id']):
        queue=pending[r['person']]
        if r['kind']=='Credit sale':
            out[r['ref']]=dict(customer=names.get(r['person'],'Customer'),paid=0,due=r['amount'],dates=[])
            queue.append(out[r['ref']])
        elif r['kind']=='Received':
            left=-r['amount']
            while left>0 and queue:
                bill=queue[0]
                n=min(left,bill['due'])
                bill['paid']+=n
                bill['due']-=n
                bill['dates'].append([r['stamp'],n])
                left-=n
                if not bill['due']:queue.popleft()
    return out

def export(q,u,d):
    rows=[fields]
    kind=d.get('type')
    if kind in ('khata','purchases'):
        rows=[['date','account','entry','product','units','amount']]
        for e in q('SELECT e.*,c.name FROM entries e JOIN contacts c ON c.id=e.person AND c.u=e.u WHERE e.u=? ORDER BY e.id DESC',(u,)):
            if (kind=='khata')==(e['kind'] in ('Credit sale','Received')):
                rows.append([str(dt.datetime.fromtimestamp(e['stamp'])),e['name'],e['kind'],e['product'],e['units'],e['amount']/100])
    elif kind=='sales':
        pay=payments(q('SELECT * FROM contacts WHERE u=?',(u,)),q('SELECT * FROM entries WHERE u=?',(u,)))
        rows=[['receipt','date','product','units','unit_price','revenue','customer','status','bill_received_once','bill_due_once_fifo','bill_gross_profit_once']]
        for s in q('SELECT * FROM sales WHERE u=? ORDER BY id DESC',(u,)):
            b=pay.get(s['ref'],dict(customer='',paid=s['total'],due=0))
            status='Paid' if not b['due'] else ('Partial' if b['paid'] else 'Udhaar')
            for i,(name,n,p) in enumerate(json.loads(s['lines'])):
                rows.append([s['id'],str(dt.datetime.fromtimestamp(s['stamp'])),name,n,p/100,n*p/100,b['customer'],status]+([None]*3 if i else [b['paid']/100,b['due']/100,s['profit']/100]))
    elif d.get('type')!='template':
        for i in q('SELECT * FROM items WHERE u=? ORDER BY id',(u,)):
            rows.append([i['name'],i['cost']/100,i['price']/100,i['qty'],i['minimum'],i['barcode'] or '',i['expiry'] or ''])
    if d.get('xlsx'):
        from openpyxl import Workbook
        f=io.BytesIO()
        w=Workbook()
        for row in rows:
            w.active.append(row)
            for cell in w.active[w.active.max_row]:
                if isinstance(cell.value,str):cell.data_type='s'
        from openpyxl.styles import Font,PatternFill
        sheet=w.active
        sheet.freeze_panes='A2'
        sheet.auto_filter.ref=sheet.dimensions
        for cell in sheet[1]:
            cell.font=Font(bold=True,color='FFFFFF')
            cell.fill=PatternFill('solid',fgColor='08675B')
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width=min(55,max(14,max(len(str(c.value)) for c in col)+5))
        if kind=='sales' and len(rows)>1:
            sheet.append(['Total',None,None,sum(r[3] for r in rows[1:]),None,round(sum(r[5] for r in rows[1:]),2),None,None]+[round(sum(r[i] or 0 for r in rows[1:]),2) for i in (8,9,10)])
        w.save(f)
        return Response(f.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    f=io.StringIO()
    for row in rows:csv.writer(f).writerow(["'"+x if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x for x in row])
    return Response(f.getvalue().encode('utf-8-sig'),media_type='text/csv')

lock=threading.Lock()
engine=None
def scan(d):
    global engine
    try:
        from rapidocr_onnxruntime import RapidOCR
        from PIL import Image,ImageOps
        import numpy as np
        im=Image.open(io.BytesIO(decode(d)))
        valid(im.width*im.height<26000000,'Photo too large')
        im=ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((2200,2200))
        with lock:
            if engine is None:engine=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
            boxes,_=engine(np.asarray(im)[:,:,::-1].copy())
    except HTTPException:raise
    except Exception:raise HTTPException(400,'OCR unavailable. Check dependencies or use a clearer JPG/PNG.')
    lines=[]
    for box,text,_ in sorted(boxes or [],key=lambda b:b[0][0][1]):
        y=sum(p[1] for p in box)/4
        if not lines or abs(lines[-1][0]-y)>max(6,(box[2][1]-box[0][1])*.6):lines.append((y,[]))
        lines[-1][1].append((box[0][0],text))
    raw=[' '.join(s for _,s in sorted(parts)) for _,parts in lines]
    items=[]
    for line in raw:
        m=re.fullmatch(r'(.+?)\s+(\d+)\s+(?:Rs\.?|₹)?\s*(\d+(?:\.\d{1,2})?)(?:\s+\d+(?:\.\d{1,2})?)?',line)
        if m and not re.search('total|gst|invoice|tax|discount',line,re.I):
            items.append([m[1],int(m[2]),m[3]])
    return dict(text='\n'.join(raw),items=items[:100])

from intelligence import plan
