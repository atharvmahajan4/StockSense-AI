"""Single-shop next-week forecasting and local question routing."""
from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache
import json, math, re

def series(q,u):
    today=date.today()
    values=defaultdict(lambda:[0]*182)
    start=(today-timedelta(days=182)).timetuple()
    import time
    for row in q('SELECT stamp,lines FROM sales WHERE u=? AND stamp>=?',(u,int(time.mktime(start)))):
        ago=(today-date.fromtimestamp(row['stamp'])).days
        if 1<=ago<=182:
            for name,n,_ in json.loads(row['lines']):
                values[name][-ago]+=n
    weekly={}
    products=[dict(p) for p in q('SELECT * FROM items WHERE u=? ORDER BY name',(u,))]
    for p in products:
        count=min(26,max(0,((today-date.fromtimestamp(p['created'])).days-1)//7))
        a=values[p['name']][-count*7:] if count else []
        weekly[p['name']]=[sum(a[i:i+7]) for i in range(0,len(a),7)]
    return products,weekly

def features(w):
    w=w[-4:]
    return [*w,sum(w)/4,w[-1]-w[-2],max(w)-min(w),w.count(0)]

def predict(weekly, *, legacy=False):
    """Fit pooled models at each cutoff. Select on 3 rolling weeks and reserve the latest for audit."""
    eligible={k:v for k,v in weekly.items() if len(v)>=12 and sum(v[:-4])>0}
    if not legacy:
        pool={k:v for k,v in weekly.items() if len(v)>=9 and sum(v[:-4])>0}
        if len(pool)>=10:
            eligible=pool
    result={}
    for k,v in weekly.items():
        pred=None
        method='Alert level only'
        if len(v)>=4 and sum(v):
            avg=sum(v[-4:-1])/3
            use_avg=abs(avg-v[-1])<=abs(v[-2]-v[-1])
            pred=math.ceil(sum(v[-3:])/3 if use_avg else v[-1])
            method='3-week mean' if use_avg else 'Last week'
        result[k]=dict(method=method,forecast=pred,audit=None,weeks=len(v))
    if not eligible:return result
    from sklearn.ensemble import ExtraTreesRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    history=defaultdict(list)
    for lag in [4,3,2,1,0]:
        train={k:v[:len(v)-lag] for k,v in eligible.items()}
        X,Y=[],[]
        for w in train.values():
            for i in range(4,len(w)):
                X.append(features(w[:i]))
                Y.append(w[i])
        future=[features(w) for w in train.values()]
        models={'Ridge':make_pipeline(StandardScaler(),Ridge(alpha=3)),
                'Extra trees':ExtraTreesRegressor(n_estimators=32,min_samples_leaf=2,random_state=5,n_jobs=1)}
        estimates={n:m.fit(X,Y).predict(future) for n,m in models.items()}
        if not legacy:
            from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
            # Learn relative demand across differently sized products.
            def relative(row):
                scale=max(1,row[4])
                return [x/scale for x in row[:7]]+[row[7],math.log1p(scale)]
            inputs=[relative(row) for row in X]
            target=[y/max(1,row[4]) for row,y in zip(X,Y)]
            ahead=[relative(row) for row in future]
            for name,model in [
                ('Random forest',RandomForestRegressor(n_estimators=48,min_samples_leaf=4,random_state=7,n_jobs=1)),
                ('Gradient boost',GradientBoostingRegressor(n_estimators=40,max_depth=2,min_samples_leaf=5,loss='huber',random_state=7))]:
                ratios=model.fit(inputs,target).predict(ahead)
                estimates[name]=[ratio*max(1,row[4]) for ratio,row in zip(ratios,future)]
        for j,(k,w) in enumerate(train.items()):
            predictions={'Last week':w[-1],'3-week mean':math.ceil(sum(w[-3:])/3)}
            predictions.update({name:max(0,round(float(a[j]))) for name,a in estimates.items()})
            history[k].append(predictions)
    for k,v in eligible.items():
        h=history[k]
        scores={name:sum(abs(h[i][name]-v[i-4]) for i in range(3))/3 for name in h[0]}
        winner=min(scores,key=scores.get)
        result[k].update(method=winner,forecast=h[4][winner],
            audit=dict(actual=v[-1],predicted=h[3][winner],baseline=v[-2],
                       scores={name:round(x,2) for name,x in scores.items()}))
    return result

def plan(q,u,d):
    from retail import valid
    budget=d.get('budget')
    valid(type(budget)==int and 0<budget<=10**10,'Enter a positive purchase budget')
    change=d.get('change',0)
    valid(type(change)==int and -100<=change<=200,'Invalid scenario')
    items,weeks=series(q,u)
    model=predict(weeks)
    rows=[]
    for p in items:
        row=model[p['name']]
        scenario=math.ceil((row['forecast'] or 0)*(100+change)/100)
        row['scenario']=scenario if row['forecast'] is not None else None
        need=max(0,scenario+p['minimum']-p['qty'])
        if p['expiry'] and p['expiry']<date.today().isoformat():
            need=0
            row['method']='Review expired stock'
        elif not p['cost']:
            need=0
            row['method']='Missing cost'
        rows.append(dict(**row,name=p['name'],cost=p['cost'],margin=p['price']-p['cost'],need=need,buy=0))
    left=budget
    if d.get('mode')=='margin':
        from scipy.optimize import milp,Bounds,LinearConstraint
        candidates=[r for r in rows if r['need'] and r['margin']>0 and r['cost']<=budget]
        if candidates:
            sol=milp(c=[-r['margin'] for r in candidates],integrality=1,
                bounds=Bounds(0,[r['need'] for r in candidates]),
                constraints=LinearConstraint([r['cost'] for r in candidates],0,budget),
                options={'time_limit':2,'mip_rel_gap':0.0})
            valid(sol.success,'Could not confirm an optimum. Try shortage mode.')
            for r,x in zip(candidates,sol.x):
                r['buy']=round(float(x))
                valid(0<=r['buy']<=r['need'],'Invalid order')
                left-=r['buy']*r['cost']
            valid(left>=0,'Budget exceeded')
        return dict(rows=rows,left=left)
    for r in sorted(rows,key=lambda x:(-x['need']/max(1,x['forecast'] or x['need']),x['cost'])):
        if r['need']:
            r['buy']=min(r['need'],left//r['cost'])
            left-=r['buy']*r['cost']
    return dict(rows=rows,left=left)

examples={
 'profit':['gross profit','profit today','aaj kitna munafa hua','meri kamai kitni hai','मुनाफा कितना है','कमाई'],
 'sales':['sales today','total revenue','aaj ki sale kitni hai','kitni bikri hui','आज की बिक्री','sales'],
 'best':['top selling products','sabse zyada kya bika','best sellers','sabse jyada bikne wala product','सबसे ज्यादा क्या बिका'],
 'credit':['kitna udhaar baki hai','khata','customer outstanding balance','pending dues','उधार कितना है'],
 'stock':['low stock','which items are running out','kya khatam hone wala hai','stock kam hai','कम स्टॉक'],
 'expiry':['expire hone wale products','expiry','expired products','expiring soon','एक्सपायरी'],
 'budget':['purchase plan','restock budget','kya kharidu','budget mein kya lena hai','खरीदारी'],
 'forecast':['next week forecast','demand prediction','agle hafte kitni demand','अगले हफ्ते की मांग']}
@lru_cache(1)
def index():
    from sklearn.feature_extraction.text import TfidfVectorizer
    vector=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5))
    pairs=[(k,s) for k,phrases in examples.items() for s in phrases]
    return vector,vector.fit_transform([s for k,s in pairs]),[k for k,s in pairs]

def ask(q,u,d):
    text=str(d.get('message','')).lower().strip()[:300]
    vec,M,labels=index()
    matches=(M@vec.transform([text]).T).toarray().ravel()
    intent=labels[matches.argmax()] if matches.max()>=.29 else ''
    if re.search(r'tomorrow|delete|remove|update|cancel',text):intent=''
    days=30 if re.search(r'\b30\b',text) else 7 if re.search(r'\b7\b|last week|pichle hafte',text) else 1
    def answer(title,source,cols=(),rows=()):
        return dict(title=title,source=source,cols=cols,rows=rows)
    def rupees(x):return f'₹{x/100:,.2f}'
    if re.search(r'tomorrow|delete|remove|update|cancel',text):
        return answer('I could not match that question.','Try a read-only question for today or the last 7 days.')
    def named(rows):
        hits=[]
        for r in rows:
            name=r['name'].lower()
            if re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',text):hits.append(r)
        if hits:
            return [r for r in rows if r in hits or any(r['name'].casefold().startswith(x['name'].casefold()+' · ') for x in hits)]
        words=set(re.findall(r'\w+',text))
        return [r for r in rows if r['name'].lower().split()[0] in words]
    if re.search(r'paise|payment|paid|diya|udhaa?r|khata|due|owe|balance|bak[ie]|उधार',text):
        people=named(list(q("SELECT id,name FROM contacts WHERE u=? AND kind='customer'",(u,))))
        if len(people)>1:return answer('Kaunsa customer?', 'Poora naam likhein.',['Customer'],[[r['name']] for r in people])
        if people:
            person=people[0]
            entries=list(q("SELECT kind,amount,ref FROM entries WHERE u=? AND person=?",(u,person['id'])))
            total=sum(r['amount'] for r in entries if r['kind']=='Credit sale')
            paid=-sum(r['amount'] for r in entries if r['kind']=='Received')
            refs={r['ref'] for r in entries if r['kind']=='Credit sale'}
            advance=sum(json.loads(r['detail'])['paid'] for r in q("SELECT ref,detail FROM journal WHERE u=? AND kind='sale'",(u,)) if r['ref'] in refs)
            total+=advance
            paid+=advance
            return answer(person['name']+' · '+rupees(total-paid)+' baaki','Khata · Billed '+rupees(total)+' · Received '+rupees(paid))
        if re.search(r'\bse\b|owe|ka udhaar',text):return answer('Customer nahi mila','Khata mein saved naam check karein.')
    if re.search(r'stock|bacha|remaining|inventory|स्टॉक',text) and not re.search(r'restock|low stock',text):
        matches=named(list(q('SELECT * FROM items WHERE u=?',(u,))))
        if matches:
            def state(r):
                if r['expiry'] and r['expiry']<date.today().isoformat():return 'Expired · sale blocked'
                return 'Low stock' if r['qty']<=r['minimum'] else 'Above alert level'
            return answer('Inventory · '+', '.join(str(r['name'])+' '+str(r['qty'])+' units' for r in matches[:5]),'Recorded quantity includes expired stock',['Product','Units','Expiry','Status'],[[r['name'],r['qty'],r['expiry'] or 'Unknown',state(r)] for r in matches])
        if re.search(r'\b(ka|ki|of)\b',text):return answer('Product nahi mila','Inventory mein naam check karein.')
    advice=bool(re.search(r'profit|munafa|margin',text) and re.search(r'kaise|badha|badh|improve|increase|grow',text))
    if advice:intent='profit'
    if re.search(r'sabse (zyada|jyada|zada)|best sell|top product',text):intent='best'
    if (advice or intent=='best') and days==1 and not re.search(r'today|aaj|आज|\b1\b',text):days=7
    ranking=bool(re.search(r'profitable|sabse.*(munafa|profit)|profit by product',text))
    if ranking:intent='profit';days=30 if days==1 and not re.search('today|aaj',text) else days
    if re.search(r'unsold|dead stock|nahi bik|nahin bik|slow moving',text):
        import time
        sold=set()
        for b in q('SELECT lines FROM sales WHERE u=? AND stamp>=?',(u,int(time.time())-30*86400)):
            sold.update(r[0] for r in json.loads(b[0]))
        rows=[[r['name'],r['qty']] for r in q('SELECT * FROM items WHERE u=? AND qty>0',(u,)) if r['name'] not in sold]
        return answer(str(len(rows))+' items with no recorded sale','Last 30 days · includes new stock',['Product','Stock'],rows)
    if not ranking and re.search(r'profit|munafa|मुनाफा',text):intent='profit'
    elif intent!='best' and re.search(r'\bsales?\b|bikri|बिक्री',text):intent='sales'
    if intent in ('sales','profit','best'):
        import time
        end=date.today()
        start=end-timedelta(days=days-1)
        if re.search('compare|comparison|badhi|growth|tulna',text) and re.search('month|mahine',text):
            start=end.replace(day=1)
        elif re.search(r'last month|pichle mahine|pichhle mahine',text):
            end=end.replace(day=1)-timedelta(days=1)
            start=end.replace(day=1)
        elif re.search(r'yesterday|\bkal\b|कल',text):start=end=end-timedelta(days=1)
        stamp=lambda day:int(time.mktime(day.timetuple()))
        bills=list(q('SELECT * FROM sales WHERE u=? AND total>0 AND stamp>=? AND stamp<?',(u,stamp(start),stamp(end+timedelta(days=1)))))
        src=f'{start} to {end} · {len(bills)} receipts · credit sales included'
        if ranking:
            from retail import margins
            rows=margins(q,u,bills)
            return answer('Product profit' if rows else 'No cost snapshots for these bills',src+' · Bills with saved costs only',['Product','Gross profit'],[[k,rupees(v)] for k,v in rows])
        if re.search('compare|comparison|badhi|badha hai|growth|tulna',text) and intent=='sales':
            earlier=start-timedelta(days=(end-start).days+1)
            prev_end=start
            if start.day==1 and re.search('month|mahine',text):
                earlier=(start-timedelta(days=1)).replace(day=1)
                prev_end=min(start,earlier+timedelta(days=end.day))
            previous=q('SELECT coalesce(sum(total),0) FROM sales WHERE u=? AND stamp>=? AND stamp<?',(u,stamp(earlier),stamp(prev_end))).fetchone()[0]
            total=sum(b['total'] for b in bills)
            return answer('Sales '+rupees(total)+' · change '+rupees(total-previous),src+' · Compared with '+str(earlier)+' to '+str(prev_end-timedelta(days=1))+' · '+rupees(previous))
        if advice:
            margin_rows=[]
            for r in q('SELECT * FROM items WHERE u=?',(u,)):
                if not r['price'] or (r['expiry'] and r['expiry']<date.today().isoformat()):continue
                margin_rows.append([r['name'],rupees(r['price']-r['cost']),round(100*(r['price']-r['cost'])/r['price'],1)])
            margin_rows.sort(key=lambda x:x[2])
            tip=('Pehle '+margin_rows[0][0]+' ka supplier rate compare karein. Discount dene se pehle margin check karein.' if margin_rows else 'Fresh stock ka cost aur selling price check karein.')
            return answer(tip,src+' · Gross profit '+rupees(sum(b['profit'] for b in bills))+' · Current prices, before expenses',['Product','Margin per unit','Margin %'],margin_rows[:5])
        if intent=='best':
            counts=defaultdict(int)
            for b in bills:
                for name,n,_ in json.loads(b['lines']):counts[name]+=n
            return answer('Top products by units sold' if counts else 'No sales in this period',src,['Product','Units'],sorted(counts.items(),key=lambda x:-x[1])[:10])
        field='profit' if intent=='profit' else 'total'
        label='Gross profit before expenses' if field=='profit' else 'Recorded sales'
        return answer(label+' · '+rupees(sum(b[field] for b in bills)),src)
    if intent=='credit':
        amount=q("SELECT coalesce(sum(amount),0) FROM entries WHERE u=? AND kind IN ('Credit sale','Received')",(u,)).fetchone()[0]
        return answer('Outstanding customer credit · '+rupees(amount),'Khata · all credit sales less payments')
    if intent in ('stock','expiry'):
        items=q('SELECT * FROM items WHERE u=? ORDER BY name',(u,))
        if intent=='stock':
            rows=[[p['name'],p['qty'],p['minimum']] for p in items if p['qty']<=p['minimum']]
            return answer(f'{len(rows)} products at or below alert level','Current inventory',['Product','Left','Alert'],rows)
        end=(date.today()+timedelta(days=30)).isoformat()
        rows=[[p['name'],p['expiry']] for p in items if p['qty'] and p['expiry'] and p['expiry']<=end]
        return answer(f'{len(rows)} dated products to review','Past expiry or due within 30 days · undated items excluded',['Product','Expiry'],rows)
    if intent=='budget':
        val=re.search(r'\d+(?:\.\d{1,2})?',text.replace(',',''))
        if not val:return answer('Enter a budget in rupees.','Try “₹5000 mein kya kharidu?”')
        from retail import paise
        amount=paise(val.group())
        a=plan(q,u,{'budget':amount})
        return answer('Suggested spend · '+rupees(amount-a['left']),'Planner · recorded costs, no order submitted',['Product','Buy','Cost'],[[r['name'],r['buy'],rupees(r['buy']*r['cost'])] for r in a['rows'] if r['buy']])
    if intent=='forecast':
        _,weeks=series(q,u)
        rows=[[k,v['forecast'],v['method']] for k,v in predict(weeks).items() if v['forecast'] is not None]
        return answer('Next 7 days' if rows else 'Not enough records to forecast','At least four complete weeks and recorded sales required',['Product','Units','Model'],rows)
    return answer('I could not match that question.','Ask about sales, profit, top products, low stock, expiry, udhaar, demand or a purchase budget.')

def benchmark(d):
    """Aggregate a file in memory. Never touches stock, receipts, or shop models."""
    from retail import decode,valid
    import csv,io
    from fastapi import HTTPException
    raw=decode(d)
    valid(len(raw)<=4_000_000,'CSV must be under 4 MB')
    try:
        reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        valid(reader.fieldnames==['date','product','units'],'Use exactly date,product,units as the header')
        daily=defaultdict(lambda:defaultdict(int))
        end=None
        for i,r in enumerate(reader,2):
            name=r['product'].strip()
            day=date.fromisoformat(r['date'])
            qty=int(r['units'])
            valid(i<=50001 and len(name) in range(1,81) and 0<=qty<=10000000 and day<=date.today(),f'Check CSV row {i}. Max 50,000 rows.')
            daily[name][day]+=qty
            valid(len(daily)<=250,'Use up to 250 products at a time')
            end=max(end,day) if end else day
        valid(end is not None,'No sales rows found')
        weeks={}
        for name,days in daily.items():
            n=min(26,((end-min(days)).days+1)//7)
            weeks[name]=[sum(days.get(end-timedelta(days=j),0) for j in range(7*k,7*k+7)) for k in reversed(range(n))]
        return dict(end=str(end),rows=[dict(name=k,**v) for k,v in predict(weeks).items()])
    except HTTPException:raise
    except Exception:raise HTTPException(400,'Check UTF-8 CSV, YYYY-MM-DD dates and whole units.')
