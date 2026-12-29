import json
import services
import intelligence
import storage, retail, datetime as dt
import sqlite3, secrets, hashlib, time, os, re, jwt
from pathlib import Path
from contextlib import closing
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from collections import defaultdict, deque
from starlette.middleware.trustedhost import TrustedHostMiddleware

demo=os.getenv("STOCKSENSE_DEMO")=="1" and not storage.url
cloud=demo or os.getenv('STOCKSENSE_CLOUD')=='1'
domain=os.getenv('STOCKSENSE_HOST') or os.getenv('RENDER_EXTERNAL_HOSTNAME')
if cloud and ((not storage.url and not demo) or not domain):raise RuntimeError('Cloud mode requires PostgreSQL and a host')
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1','testserver']+([domain] if domain else []))
attempts=defaultdict(deque)

@app.middleware('http')
async def limits(request,call_next):
    if request.method=='POST':
        size=request.headers.get('content-length','')
        if not size.isdecimal() or len(size)>10 or int(size)>11_300_000:
            return JSONResponse({'detail':'Invalid request size'},status_code=413)
        action=request.url.path.rsplit('/',1)[-1]
        if action in ('recovery','recover','backup','signup','login','google','scan','benchmark','plan','ask','outlook','explain'):
            now=time.monotonic()
            group='auth' if action in ('recover','recovery','backup','signup','login','google') else action
            key=(request.client.host if request.client else 'local',group)
            bucket=attempts[key]
            while bucket and bucket[0]<=now-60:bucket.popleft()
            if len(bucket)>=(15 if group in ('auth','scan','benchmark') else 60):
                return JSONResponse({'detail':'Wait a minute and retry'},status_code=429)
            bucket.append(now)
            if len(attempts)>2048:
                for k in list(attempts):
                    if attempts[k] and attempts[k][-1]<now-60:attempts.pop(k,None)
    r=await call_next(request)
    r.headers['X-Content-Type-Options']='nosniff'
    r.headers['X-Frame-Options']='DENY'
    r.headers['Referrer-Policy']='strict-origin-when-cross-origin'
    return r

db=Path("/tmp/stock.sqlite") if demo else Path(__file__).with_name('stock.sqlite')
cfg=Path(__file__).with_name('google-client.txt')
client=os.getenv('GOOGLE_CLIENT_ID','').strip() or (cfg.read_text(encoding='utf-8-sig').strip() if cfg.exists() else '')
if not re.fullmatch(r'[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com',client):
    client=''
keys=jwt.PyJWKClient('https://www.googleapis.com/oauth2/v3/certs',timeout=5)

def connect():
    if storage.url:return storage.PG()
    c=sqlite3.connect(db)
    c.row_factory=sqlite3.Row
    return c

def initialize(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS recovery(member BIGINT PRIMARY KEY,digest TEXT,expires BIGINT);
    CREATE TABLE IF NOT EXISTS journal(id INTEGER PRIMARY KEY,u INTEGER,actor INTEGER,kind TEXT,ref TEXT,stamp INTEGER,detail TEXT,UNIQUE(u,kind,ref));
    CREATE TABLE IF NOT EXISTS installation(id INTEGER PRIMARY KEY,scope TEXT);
    CREATE TABLE IF NOT EXISTS staff(member BIGINT PRIMARY KEY,owner BIGINT,job TEXT,active INTEGER);
    CREATE TABLE IF NOT EXISTS operators(owner BIGINT,ref TEXT,member BIGINT,PRIMARY KEY(owner,ref));
    CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY,u INTEGER,kind TEXT,name TEXT COLLATE NOCASE,phone TEXT,UNIQUE(u,kind,name));
    CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY,u INTEGER,person INTEGER,kind TEXT,amount INTEGER,product TEXT,units INTEGER,ref TEXT,stamp INTEGER,UNIQUE(u,ref));
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,login TEXT UNIQUE,secret TEXT,shop TEXT);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,u INTEGER,expires INTEGER);
    CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY,u INTEGER,name TEXT COLLATE NOCASE,
    cost INTEGER,price INTEGER,qty INTEGER,minimum INTEGER,UNIQUE(u,name));
    CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY,u INTEGER,total INTEGER,profit INTEGER,
    lines TEXT,stamp INTEGER,ref TEXT,UNIQUE(u,ref));
    """)

    if 'barcode' not in [r[1] for r in c.execute('pragma table_info(items)')]:
        c.execute('ALTER TABLE items ADD COLUMN barcode TEXT')
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS shop_code ON items(u,barcode)')
    columns={r[1] for r in c.execute('pragma table_info(items)')}
    if 'expiry' not in columns:c.execute('ALTER TABLE items ADD COLUMN expiry TEXT')
    if 'created' not in columns:
        c.execute('ALTER TABLE items ADD COLUMN created BIGINT')
        c.execute('UPDATE items SET created=?',(int(time.time()),))
    c.execute('INSERT OR IGNORE INTO installation VALUES(1,?)',(secrets.token_hex(12),))
    scope=c.execute('SELECT scope FROM installation WHERE id=1').fetchone()[0]
    c.commit()

    return scope

def startup():
    for delay in (1,2,4,8,None):
        try:
            with closing(connect()) as c:
                return initialize(c)
        except Exception as exc:
            if not storage.url or delay is None or not isinstance(exc,storage.psycopg.OperationalError):
                raise
            print(f"Database not ready, retrying startup in {delay}s",flush=True)
            time.sleep(delay)

scope=startup()

@app.get('/ready')
def ready():
    health()
    return JSONResponse({'ready': True},headers={'Access-Control-Allow-Origin':'*','Cache-Control':'no-store'})

@app.get('/health')
def health():
    with closing(connect()) as c:
        c.execute('SELECT 1')
    return {'status':'ok','googleConfigured':bool(client),'postgres':bool(storage.url),'temporaryDemo':demo}

@app.get('/benchmark.json')
def evaluation():
    return FileResponse(Path(__file__).with_name('benchmark.json'),media_type='application/json')

@app.get('/recovery.js')
def recovery_script():
    return FileResponse(Path(__file__).with_name('recovery.js'),media_type='text/javascript',headers={'Cache-Control':'no-cache'})

@app.get('/reader.js')
def reader():
    return FileResponse(Path(__file__).with_name('reader.js'),media_type='text/javascript')

@app.get('/')
def home():
    page=Path(__file__).with_name('index.html')
    if demo:
        from fastapi.responses import HTMLResponse
        banner='<aside style="background:#fff1cb;color:#493100;text-align:center;padding:12px"><b>Temporary demo</b> · Use sample data and a unique test password. Accounts and sales reset on server restart or redeploy.</aside>'
        return HTMLResponse(page.read_text(encoding="utf8").replace("</style>", "</style>"+banner,1))
    return FileResponse(page)

def check(ok,msg='Check your inputs'):
    if not ok: raise HTTPException(400,msg)

def password(p,salt):
    return hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),600000).hex()

def num(v,low=0):
    check(type(v)==int and low<=v<=10000000,'Invalid quantity or amount')
    return v

@app.post('/api/{action}')
def api(action:str,d:dict,request:Request,response:Response):
    check(request.headers.get('x-stock')=='1')
    response.headers['Cache-Control']='no-store'
    token=request.cookies.get('sid','')
    with closing(connect()) as c,c:
        q=c.execute
        if action=='recover':
            pw=d.get('password','')
            check(isinstance(pw,str) and 10<=len(pw)<=256,'Use 10–256 characters')
            digest=hashlib.sha256(str(d.get('code','')).strip().encode()).hexdigest()
            row=q('SELECT id FROM users WHERE login=? AND secret IS NOT NULL',(str(d.get('email','')).lower().strip(),)).fetchone()
            check(row and q('DELETE FROM recovery WHERE member=? AND digest=? AND expires>?',(row[0],digest,int(time.time()))).rowcount,'Invalid or expired recovery code')
            salt=secrets.token_hex(16)
            q('UPDATE users SET secret=? WHERE id=?',(salt+password(pw,salt),row[0]))
            q('DELETE FROM sessions WHERE u=?',(row[0],))
            return {'reset':True}
        if action in ('signup','login','google'):
            if action=='google':
                check(client,'Google is not configured')
                try:
                    raw=d['credential']
                    key=keys.get_signing_key_from_jwt(raw).key
                    info=jwt.decode(raw,key,algorithms=['RS256'],audience=client,
                        issuer=['accounts.google.com','https://accounts.google.com'],
                        options={'require':['exp','sub','iat','iss','aud']})
                except Exception:
                    raise HTTPException(401,'Google verification failed')
                login='google:'+info['sub']
                q("INSERT OR IGNORE INTO users(login,shop) VALUES(?,?)",(login,'My shop'))
            else:
                login=d['email'].lower().strip()
                p=d['password']
                check(re.fullmatch(r'[^\s@:]+@[^\s@]+\.[^\s@]+',login) and 8<=len(p)<=256,'Enter a valid email and 8–256 character password')
                if action=='signup':
                    salt=secrets.token_hex(16)
                    shop=d['shop'].strip()
                    check(0<len(shop)<=60,'Enter shop name')
                    check(q('INSERT OR IGNORE INTO users(login,secret,shop) VALUES(?,?,?)',
                        (login,salt+password(p,salt),shop)).rowcount,'Email already registered')
                else:
                    row=q('SELECT secret FROM users WHERE login=?',(login,)).fetchone()
                    check(row and secrets.compare_digest(password(p,row[0][:32]),row[0][32:]),'Incorrect email or password')
            u=q('SELECT id FROM users WHERE login=?',(login,)).fetchone()[0]
            q('DELETE FROM sessions WHERE expires<=?',(int(time.time()),))
            token=secrets.token_urlsafe(32)
            q('INSERT INTO sessions VALUES(?,?,?)',(token,u,int(time.time())+86400))
            response.set_cookie('sid',token,secure=cloud,httponly=True,samesite='strict',max_age=86400)
        if action=='logout':
            q('DELETE FROM sessions WHERE token=?',(token,))
            response.delete_cookie('sid')
            return {}
        row=q('SELECT u,shop FROM users JOIN sessions ON users.id=u WHERE token=? AND expires>?',(token,int(time.time()))).fetchone()
        if not row:
            if action in ('backup','recovery'):raise HTTPException(401,'Sign in again')
            return {'client':client}
        u,shop=row['u'],row['shop']
        actor=u
        job='Owner'
        employee=q('SELECT owner,job,active FROM staff WHERE member=?',(actor,)).fetchone()
        if employee:
            if not employee['active']:raise HTTPException(403,'Staff access disabled')
            u,job=employee['owner'],employee['job']
            shop=q('SELECT shop FROM users WHERE id=?',(u,)).fetchone()[0]
            allowed={'recovery','state','login','google','logoutAll','password'}
            if job=='Cashier':allowed.add('sale')
            if job=='Accountant':allowed.update(['export','payment'])
            if job=='Manager':allowed.update(['edit','batch','expense','supplierPay','sale','export','ask','benchmark','plan','scan','preview','expiry','add','bulk','barcode','restock','contact','purchase','payment','invoice','outlook'])
            if action not in allowed:raise HTTPException(403,'Your role does not allow this action')
        identity=f'{scope}-{u}-{actor}'
        if d.get('identity',identity)!=identity:raise HTTPException(409,'Account changed. Reload before continuing.')
        if action=='logoutAll':
            q('DELETE FROM sessions WHERE u=?',(actor,))
            response.delete_cookie('sid')
            return {}
        if action=='outlook':return services.outlook(d)
        if action=='explain':
            check(not cloud or os.getenv('STOCKSENSE_ENABLE_GEMINI')=='1','Cloud AI disabled')
            return services.explain(d)
        if action=='recovery':
            secret=q('SELECT secret FROM users WHERE id=?',(actor,)).fetchone()[0]
            check(secret and secrets.compare_digest(password(str(d.get('password','')),secret[:32]),secret[32:]),'Use current password. Google users recover through Google.')
            code=secrets.token_urlsafe(24)
            q('DELETE FROM recovery WHERE member=?',(actor,))
            q('INSERT INTO recovery VALUES(?,?,?)',(actor,hashlib.sha256(code.encode()).hexdigest(),int(time.time())+90*86400))
            return {'code':code}
        if action=='password':
            q('DELETE FROM recovery WHERE member=?',(actor,))
            pw=d.get('newPassword','')
            old=d.get('currentPassword','')
            secret=q('SELECT secret FROM users WHERE id=?',(actor,)).fetchone()[0]
            check(secret and secrets.compare_digest(password(old,secret[:32]),secret[32:]),'Wrong current password or Google login')
            check(10<=len(pw)<=256,'Use 10 or more characters')
            salt=secrets.token_hex(16)
            q('UPDATE users SET secret=? WHERE id=?',(salt+password(pw,salt),actor))
            q('DELETE FROM sessions WHERE u=? AND token<>?',(actor,token))
        if action=='staff':
            login=str(d.get('email','')).lower().strip()
            pw=str(d.get('password',''))
            role=d.get('job')
            check(role in ('Cashier','Manager','Accountant') and re.fullmatch(r'[^\s@:]+@[^\s@]+\.[^\s@]+',login) and 10<=len(pw)<=256,'Check email, role and password (10+ characters)')
            salt=secrets.token_hex(16)
            check(q('INSERT OR IGNORE INTO users(login,secret,shop) VALUES(?,?,?)',(login,salt+password(pw,salt),shop)).rowcount,'Use a new employee login')
            member=q('SELECT id FROM users WHERE login=?',(login,)).fetchone()[0]
            q('INSERT INTO staff VALUES(?,?,?,1)',(member,u,role))
        if action=='access':
            member=num(d.get('member'),1)
            check(q('UPDATE staff SET active=1-active WHERE member=? AND owner=?',(member,u)).rowcount)
            q('DELETE FROM sessions WHERE u=?',(member,))
        if action=='backup':
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            pw=d.get('password','')
            check(isinstance(pw,str) and 12<=len(pw)<=256,'Use 12–256 characters')
            if storage.url:q('SELECT id FROM users WHERE id=? FOR UPDATE',(u,))
            else:q('BEGIN IMMEDIATE')
            with closing(sqlite3.connect(':memory:')) as local:
                initialize(local)
                salt=secrets.token_hex(16)
                local.execute('INSERT INTO users(id,login,secret,shop) VALUES(?,?,?,?)',(u,'owner@backup.local',salt+password(pw,salt),shop))
                for table in ('contacts','entries','items','sales','journal'):
                    for row in q('SELECT * FROM '+table+' WHERE u=?',(u,)):
                        values=dict(row)
                        local.execute('INSERT INTO '+table+' ('+','.join(values)+') VALUES ('+','.join('?' for _ in values)+')',tuple(values.values()))
                local.commit()
                nonce=secrets.token_bytes(12);salt=secrets.token_bytes(16)
                key=hashlib.pbkdf2_hmac('sha256',pw.encode(),salt,600000)
                data=salt+nonce+AESGCM(key).encrypt(nonce,local.serialize(),b'StockSense-1')
                return Response(content=data,media_type='application/octet-stream',headers={'Cache-Control':'no-store'})
        if action=='benchmark':return intelligence.benchmark(d)
        if action=='ask':return intelligence.ask(q,u,d)
        if action=='plan':return retail.plan(q,u,d)
        if action=='scan':return retail.scan(d)
        if action=='preview':return retail.read_rows(d)
        if action=='export':return retail.export(q,u,d)
        if storage.url:q('SELECT id FROM users WHERE id=? FOR UPDATE',(u,))
        def log(kind,ref,detail):
            q('INSERT INTO journal(u,actor,kind,ref,stamp,detail) VALUES(?,?,?,?,?,?)',(u,actor,kind,ref,int(time.time()),json.dumps(detail)))
        if action in ('edit','delete','batch','expense','supplierPay','refund'):
            q('BEGIN IMMEDIATE')
            key=d.get('ref')
            check(isinstance(key,str) and 1<=len(key)<=64)
            if not q('SELECT id FROM journal WHERE u=? AND kind=? AND ref=?',(u,action,key)).fetchone():
                info=retail.change(q,u,action,d,num)
                log(action,key,info)
        if action in ('access','staff','payment','contact','expiry','restock','add','bulk','barcode','invoice'):
            if action in ('payment','invoice'):
                if isinstance(d.get('ref'),str) and not q('SELECT id FROM journal WHERE u=? AND kind=? AND ref=?',(u,action,d['ref'])).fetchone():
                    log(action,d['ref'],{})
            else:log(action,secrets.token_hex(16),{})
        if action=='expiry':
            check(q('UPDATE items SET expiry=? WHERE u=? AND id=?',(retail.expiry(d.get('expiry')),u,num(d.get('id'),1))).rowcount)
        if action in ('add','barcode','bulk'):
            rows=d.get('rows') if action=='bulk' else [d]
            check(isinstance(rows,list) and 0<len(rows)<=1000)
            for r in rows:
                code=str(r.get('barcode','')).strip() or None
                check(code is None or re.fullmatch('[A-Za-z0-9._-]{1,64}',code),'Invalid barcode')
                if action=='barcode':
                    try:
                        check(q('UPDATE items SET barcode=? WHERE u=? AND id=?',(code,u,num(d.get('id'),1))).rowcount)
                    except sqlite3.IntegrityError:
                        check(False,'Barcode already in use')
                else:
                    name=r['name'].strip()
                    check(0<len(name)<=80)
                    check(q('INSERT OR IGNORE INTO items(u,name,cost,price,qty,minimum,barcode,expiry,created) VALUES(?,?,?,?,?,?,?,?,?)',
                        (u,name,num(r['cost']),num(r['price'],1),num(r['qty']),num(r['minimum']),code,retail.expiry(r.get('expiry')),int(time.time()))).rowcount,'Duplicate product name or barcode. No changes saved.')
        if action=='restock':
            check(q('UPDATE items SET qty=qty+? WHERE u=? AND id=? AND qty+?<=10000000',
                (num(d['qty'],1),u,num(d['id']),d['qty'])).rowcount)
        if action=='contact':
            kind=d.get('kind')
            name=str(d.get('name','')).strip()
            phone=str(d.get('phone','')).strip()
            check(kind in ('supplier','customer') and 0<len(name)<=60 and re.fullmatch(r'[0-9 +()-]{0,20}',phone))
            check(q('INSERT OR IGNORE INTO contacts(u,kind,name,phone) VALUES(?,?,?,?)',(u,kind,name,phone)).rowcount,'Name already registered')
        def contact(kind):
            person=num(d.get('person'),1)
            check(q('SELECT id FROM contacts WHERE u=? AND id=? AND kind=?',(u,person,kind)).fetchone(),'Choose a valid contact')
            return person
        def record(person,kind,amount,product='',units=0,suffix=''):
            q('INSERT INTO entries(u,person,kind,amount,product,units,ref,stamp) VALUES(?,?,?,?,?,?,?,?)',
              (u,person,kind,amount,product,units,ref+suffix,int(time.time())))
        if action in ('purchase','payment','invoice'):
            if action=='purchase':q('BEGIN IMMEDIATE')
            ref=d.get('ref')
            check(isinstance(ref,str) and 1<=len(ref)<=64)
            if action=='invoice':
                ref='invoice:'+ref
                check(isinstance(d.get('rows'),list) and 0<len(d['rows'])<=100)
            if not q('SELECT id FROM entries WHERE u=? AND ref=?',(u,ref)).fetchone():
                if action!='payment':
                    person=contact('supplier')
                    invoice=str(d.get('invoiceNo','')).strip()
                    check(len(invoice)<=60)
                    journal=retail.history(q,u)
                    check(not invoice or not any(e['kind']=='purchase' and e['data']['person']==person and e['data']['invoice'].casefold()==invoice.casefold() for e in journal),'Invoice already recorded for this supplier')
                    gross=0
                    for idx,r in enumerate(d['rows'] if action=='invoice' else [d]):
                        n=num(r.get('units'),1)
                        cost=num(r.get('cost'),1)
                        it=q('SELECT * FROM items WHERE id=? AND u=?',(num(r.get('product'),1),u)).fetchone()
                        check(it and it['qty']+n<=10000000)
                        qty=it['qty']+n
                        avg=(it['qty']*it['cost']+n*cost+qty//2)//qty
                        q('UPDATE items SET qty=?,cost=? WHERE id=? AND u=?',(qty,avg,it['id'],u))
                        gross+=n*cost
                        record(person,'Purchase',n*cost,it['name'],n,suffix=':'+str(idx) if idx else '')
                    paid=d.get('paid',gross)
                    check(type(paid)==int and 0<=paid<=gross,'Check supplier payment')
                    log('purchase',ref,dict(invoice=invoice,person=person,total=gross,paid=paid))
                else:
                    person=contact('customer')
                    amount=d.get('amount')
                    balance=q('SELECT coalesce(sum(amount),0) FROM entries WHERE u=? AND person=?',(u,person)).fetchone()[0]
                    check(type(amount)==int and 0<amount<=balance,'Payment must be within the outstanding balance')
                    record(person,'Received',-amount)
        if action=='sale':
            check(job!='Cashier' or d.get('person') is None,'Cashier can record paid sales only')
            q('BEGIN IMMEDIATE')
            ref=d['ref']
            check(isinstance(ref,str) and 1<=len(ref)<=64)
            if not q('SELECT id FROM sales WHERE u=? AND ref=?',(u,ref)).fetchone():
                check(0<len(d['cart'])<=100)
                total=profit=0
                lines=[]; products=[]
                for k,v in d['cart'].items():
                    num(v,1)
                    item=q('SELECT * FROM items WHERE id=? AND u=?',(k,u)).fetchone()
                    check(item and item['qty']>=v,'Insufficient stock. Refresh and retry.')
                    if 'prices' in d:check(d['prices'].get(k)==item['price'],'Selling price changed. Review pending sale.')
                    q('UPDATE items SET qty=qty-? WHERE id=? AND u=?',(v,k,u))
                    check(not item['expiry'] or item['expiry']>=dt.date.today().isoformat(),'Product past recorded expiry')
                    total+=v*item['price']
                    profit+=v*(item['price']-item['cost'])
                    products.append([item['id'],item['cost']])
                    lines.append([item['name'],v,item['price']])
                method=d.get('method','Unspecified')
                check(method in ('Cash','UPI','Card','Unspecified'))
                discount=num(d.get('discount',0))
                rate=num(d.get('gst',0))
                check(discount<total and rate<=4000,'Check discount and GST')
                tax=((total-discount)*rate+5000)//10000
                total+=tax-discount
                profit-=discount
                paid=d.get('advance',0) if d.get('person') is not None else total
                check(type(paid)==int and 0<=paid<=total,'Check payment amount')
                log('sale',ref,dict(method=method,discount=discount,gst=rate,tax=tax,paid=paid,products=products,original=lines))
                q('INSERT INTO sales(u,total,profit,lines,stamp,ref) VALUES(?,?,?,?,?,?)',
                  (u,total,profit,json.dumps(lines),int(time.time()),ref))
                q('INSERT INTO operators VALUES(?,?,?)',(u,ref,actor))
                if d.get('person') is not None:
                    person=contact('customer')
                    if paid<total:record(person,'Credit sale',total-paid)
        staff=[]
        if job=='Owner':
            staff=[dict(x) for x in q("""SELECT login,member,job,active,
                 (SELECT count(*) FROM operators WHERE operators.member=staff.member AND operators.owner=staff.owner) AS bills
                 FROM staff JOIN users ON users.id=member WHERE owner=? ORDER BY login""",(u,))]
        state=dict(shop=shop,identity=identity,role=job,staff=staff,
            gemini=bool(job=='Owner' and (not cloud or os.getenv('STOCKSENSE_ENABLE_GEMINI')=='1') and os.getenv('GEMINI_API_KEY') and os.getenv('GEMINI_MODEL')),
            contacts=[],entries=[],items=[dict(r) for r in q('SELECT * FROM items WHERE u=? ORDER BY name',(u,))],sales=[])
        if job=='Cashier':
            for p in state['items']:p.pop('cost')
            state['sales']=[dict(r) for r in q('SELECT id,total,lines,stamp,sales.ref FROM sales JOIN operators ON sales.u=operators.owner AND sales.ref=operators.ref WHERE sales.u=? AND member=? ORDER BY id DESC',(u,actor))]
        else:
            state.update(contacts=[dict(r) for r in q('SELECT * FROM contacts WHERE u=? ORDER BY name',(u,))],
                    entries=[dict(r) for r in q('SELECT * FROM entries WHERE u=? ORDER BY id DESC',(u,))],
                    sales=[dict(r) for r in q('SELECT * FROM sales WHERE u=? ORDER BY id DESC',(u,))])
            pay=retail.payments(state['contacts'],state['entries'])
            for bill in state['sales']:
                bill['settlement']=pay.get(bill['ref'])
        history=retail.history(q,u)
        if job!='Cashier':state['journal']=[{**e,'data':{}} if e['kind']=='sale' else e for e in history]
        meta={e['ref']:e['data'] for e in history if e['kind']=='sale'}
        for b in state['sales']:
            m=meta.get(b['ref'])
            if m:
                b['info']={k:v for k,v in m.items() if k not in ('products','original')}
                if job!='Cashier':b['costs']=[r[1] for r in m['products']]
                if b.get('settlement'):b['settlement']['paid']+=m['paid']
        return state
