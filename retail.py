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
        names=set();codes=set()
        for r in out:
            name=r['name'].casefold();code=r['barcode']
            valid(0<len(name)<=80 and name not in names,'Check missing or duplicate product names')
            valid(not code or (code not in codes and re.fullmatch('[A-Za-z0-9._-]{1,64}',code)),'Invalid or duplicate barcode')
            valid(r['price']>0 and all(0<=r[k]<=10000000 for k in ('cost','price','qty','minimum')),'Check prices and quantities')
            names.add(name);codes.add(code)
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
        saleinfo={e['ref']:e['data'] for e in history(q,u) if e['kind']=='sale'}
        rows=[['receipt','date','product','units','unit_price','before_discount_and_tax','customer','status','bill_received_once','bill_due_once_fifo','bill_gross_profit_once','mode','discount_once','gst_once','bill_total_once']]
        for s in q('SELECT * FROM sales WHERE u=? ORDER BY id DESC',(u,)):
            b=pay.get(s['ref'],dict(customer='',paid=s['total'],due=0))
            m=saleinfo.get(s['ref'],{})
            if s['ref'] in pay:b['paid']+=m.get('paid',0)
            status='Paid' if not b['due'] else ('Partial' if b['paid'] else 'Udhaar')
            for i,(name,n,p) in enumerate(json.loads(s['lines'])):
                rows.append([s['id'],str(dt.datetime.fromtimestamp(s['stamp'])),name,n,p/100,n*p/100,b['customer'],status]+([None]*3 if i else [b['paid']/100,b['due']/100,s['profit']/100])+([None]*4 if i else [m.get('method','Unspecified'),m.get('discount',0)/100,m.get('tax',0)/100,s['total']/100]))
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
            sheet.append(['Total',None,None,sum(r[3] for r in rows[1:]),None,round(sum(r[5] for r in rows[1:]),2),None,None]+[round(sum(r[i] or 0 for r in rows[1:]),2) for i in (8,9,10)]+[None]+[round(sum(r[i] or 0 for r in rows[1:]),2) for i in (12,13,14)])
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

def history(q,u):
    return [dict(kind=r['kind'],ref=r['ref'],actor=r['actor'],stamp=r['stamp'],data=json.loads(r['detail']))
            for r in q('SELECT * FROM journal WHERE u=? ORDER BY id DESC',(u,))]

def change(q,u,action,d,num):
    if action=='expense':
        label=str(d.get('label','')).strip()
        valid(0<len(label)<=80,'Enter expense description')
        return dict(label=label,amount=num(d.get('amount'),1))
    if action=='supplierPay':
        who=num(d.get('person'),1)
        amount=num(d.get('paid'),1)
        due=sum(e['data'].get('total',0)-e['data']['paid'] for e in history(q,u)
                if e['kind'] in ('purchase','supplierPay') and e['data']['person']==who)
        valid(amount<=due,'Payment exceeds recorded supplier balance')
        return dict(person=who,paid=amount)
    if action=='refund':
        bill=q('SELECT * FROM sales WHERE id=? AND u=?',(num(d.get('id'),1),u)).fetchone()
        valid(bill and bill['total']>0,'Select an active bill')
        entry=q("SELECT * FROM journal WHERE kind='sale' AND u=? AND ref=?",(u,bill['ref'])).fetchone()
        valid(entry,'Older bills have no saved cost snapshot')
        m=json.loads(entry['detail'])
        lines=json.loads(bill['lines'])
        valid(d.get('expected')==bill['total'],'Bill changed. Refresh first.')
        credit=q("SELECT * FROM entries WHERE u=? AND ref=? AND kind='Credit sale'",(u,bill['ref'])).fetchone()
        if credit:
            settlement=payments([],q('SELECT * FROM entries WHERE u=?',(u,)))[bill['ref']]
            valid(not settlement['paid'] and not m['paid'],'Credit bill already has payments. Reconcile manually.')
        cancel=d.get('line') is None
        valid(cancel or not (m['tax'] or m['discount']),'Use full cancellation for a discounted or taxed sale')
        idx=None if cancel else num(d['line'])
        valid(cancel or idx<len(lines),'Choose item')
        removed=[]; keep=[]; cost=amount=0; products=[]
        for i,(name,n,price) in enumerate(lines):
            pid,unit=m['products'][i]
            count=n if cancel else num(d.get('units'),1) if idx==i else 0
            valid(count<=n,'Too many units')
            if count:
                valid(q('UPDATE items SET qty=qty+? WHERE id=? AND u=? AND qty+?<=10000000',(count,pid,u,count)).rowcount,'Check original stock record')
                cost+=count*unit
                amount+=price*count
                removed.append([name,count,price])
            if count<n:
                keep.append([name,n-count,price])
                products.append([pid,unit])
        if cancel:amount=bill['total']
        profit=0 if not keep else bill['profit']-amount+cost
        q('UPDATE sales SET total=?,profit=?,lines=? WHERE u=? AND id=?',(bill['total']-amount,profit,json.dumps(keep),u,bill['id']))
        if credit:
            q('UPDATE entries SET amount=amount-? WHERE u=? AND id=?',(amount,u,credit['id']))
        m.update(products=products,paid=0 if credit else bill['total']-amount)
        if not keep:m.update(tax=0,discount=0,gst=0)
        q('UPDATE journal SET detail=? WHERE id=?',(json.dumps(m),entry['id']))
        return dict(bill=bill['id'],items=removed,amount=amount,credit=bool(credit),cancelled=not keep,originalTotal=bill['total'],originalProfit=bill['profit'])
    p=q('SELECT * FROM items WHERE id=? AND u=?',(num(d.get('id'),1),u)).fetchone()
    valid(p,'Product missing')
    if action=='delete':
        valid(not p['qty'],'Only remove zero-stock products')
        valid(not any(any(x[0]==p['id'] for x in e['data']['products']) for e in history(q,u) if e['kind']=='sale'),'Keep this product for possible returns')
        q('DELETE FROM items WHERE u=? AND id=?',(u,p['id']))
        return dict(name=p['name'])
    if action=='batch':
        label=str(d.get('batch','')).strip()
        name=p['name']+' · '+label
        day=expiry(d.get('expiry'))
        valid(label and len(name)<=80 and day,'Supply a batch number and expiry')
        valid(q('INSERT OR IGNORE INTO items(u,name,cost,price,qty,minimum,expiry,created) VALUES(?,?,?,?,?,?,?,?)',
            (u,name,num(d.get('cost')),p['price'],num(d.get('qty')),p['minimum'],day,int(time.time()))).rowcount,'Duplicate batch')
        return dict(parent=p['id'],name=name,expiry=day)
    price=num(d.get('price'),1);minimum=num(d.get('minimum'))
    q('UPDATE items SET price=?,minimum=?,expiry=? WHERE id=? AND u=?',(price,minimum,expiry(d.get('expiry')),p['id'],u))
    return dict(name=p['name'],oldPrice=p['price'],price=price,minimum=minimum)

def margins(q,u,bills):
    meta={e['ref']:e['data'] for e in history(q,u) if e['kind']=='sale'}
    amounts={}
    for b in bills:
        m=meta.get(b['ref'])
        if not m:continue
        subtotal=b['total']-m['tax']+m['discount']
        base=allocated=0
        for (name,n,p),(_,cost) in zip(json.loads(b['lines']),m['products']):
            base+=n*p
            share=base*m['discount']//subtotal
            amounts[name]=amounts.get(name,0)+n*(p-cost)-(share-allocated)
            allocated=share
    return sorted(amounts.items(),key=lambda r:-r[1])
