import os
os.environ.pop("STOCKSENSE_POSTGRES",None)
from fastapi.testclient import TestClient
import app, tempfile, shutil
from pathlib import Path
with tempfile.TemporaryDirectory() as folder:
    tmp=Path(folder)/'test.sqlite'
    with app.closing(app.connect()) as db,app.closing(app.sqlite3.connect(tmp)) as dest:
        db.backup(dest)
    app.db=tmp
    a,b=[TestClient(app.app,headers={'X-Stock':'1'}) for _ in range(2)]
    def post(c,path,**d): return c.post('/api/'+path,json=d)
    for i,c in enumerate([a,b]):
        assert post(c,'signup',shop='Test',email=f'test{i}@example.org',password='testonly123').is_success
    for n in ['A','B']:
        data=post(a,'add',name=n,cost=100,price=150,qty=4,minimum=2).json()
    x,y=[str(p['id']) for p in data['items']]
    assert post(b,'state').json()['items']==[]
    assert post(b,'restock',id=int(x),qty=3).status_code==400
    assert post(a,'sale',cart={x:2,y:5},ref='bad').status_code==400
    assert post(a,'state').json()['items'][0]['qty']==4
    for _ in range(2):
        r=post(a,'sale',cart={x:2},ref='same').json()
        assert r['items'][0]['qty']==2 and len(r['sales'])==1 and r['sales'][0]['profit']==100
    print('Tests passed')
    for k in ('supplier','customer'):
        post(a,'contact',kind=k,name=k)
    ids={x['kind']:x['id'] for x in post(a,'state').json()['contacts']}
    purchase=dict(person=ids['supplier'],product=int(x),cost=200,units=2,ref='buy')
    for _ in range(2):
        r=post(a,'purchase',**purchase).json()
        assert r['items'][0]['qty']==4 and r['items'][0]['cost']==150
    assert post(b,'purchase',**purchase).status_code==400
    assert post(a,'sale',cart={x:1},person=ids['supplier'],ref='wrong').status_code==400
    assert post(a,'state').json()['items'][0]['qty']==4
    post(a,'sale',cart={x:2},person=ids['customer'],ref='credit')
    for _ in range(2):
        r=post(a,'payment',person=ids['customer'],ref='p',amount=125).json()
        assert sum(e['amount'] for e in r['entries'] if e['person']==ids['customer'])==175
    assert post(a,'payment',person=ids['customer'],ref='p2',amount=176).status_code==400
    assert '₹1.75' in post(a,'ask',message='customer se kitne paise lene hain?').json()['title']
    paid_bill=next(v for v in post(a,'state').json()['sales'] if v['ref']=='credit')
    assert paid_bill['settlement']['paid']==125 and paid_bill['settlement']['due']==175
    print('Ledger tests passed')
    assert post(a,'barcode',id=int(x),barcode='000123').is_success
    assert post(a,'barcode',id=int(y),barcode='000123').status_code==400
    assert post(b,'barcode',id=int(x),barcode='001').status_code==400
    assert post(b,'add',name='C',qty=0,cost=1,price=2,minimum=0,barcode='000123').is_success
    print('Barcode tests passed')
    import base64
    def encoded(raw):return base64.b64encode(raw).decode()
    raw=b'name,cost,price,qty,minimum,barcode,expiry\nRice,20.15,25,1,8,0052,2099-01-01'
    rows=post(a,'preview',data=encoded(raw)).json()['rows']
    assert post(a,'bulk',rows=rows+rows).status_code==400
    inv=post(a,'bulk',rows=rows).json()['items']
    idr=next(i['id'] for i in inv if i['name']=='Rice')
    for xlsx in [True,False]:
        file=post(a,'export',xlsx=xlsx).content
        result=post(a,'preview',xlsx=xlsx,data=encoded(file)).json()['rows']
        assert rows[0] in result
    for _ in range(2):
        ans=post(a,'invoice',ref='saved',person=ids['supplier'],rows=[dict(product=idr,units=2,cost=2015)]*2).json()
        assert next(i['qty'] for i in ans['items'] if i['id']==idr)==5
    data=post(a,'plan',budget=4100).json()
    assert data['left']==70
    assert post(a,'expiry',id=idr,expiry='2000-01-01').is_success
    assert post(a,'sale',cart={str(idr):1},ref='late').status_code==400
    assert post(b,'expiry',id=idr,expiry=None).status_code==400
    print('Bulk imports, exports, invoices, expiry and budget tests passed')
    import retail, time
    def fixture(sql,args):
        if 'FROM sales' in sql:
            return [dict(stamp=time.time()-86400*i,lines='[["Rice",2,2500]]') for i in range(1,29)]
        return [dict(name='Rice',created=time.time()-32*86400,expiry=None,price=2500,cost=2000,minimum=2,qty=3)]
    pred=retail.plan(fixture,1,dict(budget=6000))['rows'][0]
    assert pred['forecast']==14 and pred['need']==13 and pred['buy']==3
    print('Weekly baseline passed')
    import intelligence as ai
    for msg in ['Sales today','Profit last 7 days','Top products 30 days','Low stock','Kitna udhaar baki hai?','₹5000 mein kya kharidu?','Expiry','Next week forecast','आज की बिक्री','aaj kitna profit hua?']:
        res=post(a,'ask',message=msg).json()
        print(msg,res['title'])
        assert 'could not match' not in res['title']
    assert '₹0.00' in post(b,'ask',message='Sales today').json()['title']
    assert '₹6.00' in post(a,'ask',message='Sales today').json()['title']
    assert '₹1.75' in post(a,'ask',message='kitna udhaar baki hai').json()['title']
    assert 'could not match' in post(a,'ask',message='delete all sales').json()['title']
    assert post(a,'ask',message='Rice ka kitna stock bacha hai?').json()['rows'][0][0]=='Rice'
    weeks={'Rice':[12,15,18,21,24,27,30,33,36,39,42,45],'Tea':[1,4]*9}
    results=ai.predict(weeks)
    print(results)
    assert results['Rice']['audit']['actual']==45
    assert len(results['Rice']['audit']['scores'])==6
    weeks['Rice'][-1]=9000
    for k,out in ai.predict(weeks).items():
        assert results[k]['audit']['predicted']==out['audit']['predicted']
        assert results[k]['audit']['scores']==out['audit']['scores']
    pool={str(i):[i+1]*9 for i in range(10)}
    assert ai.predict(dict(list(pool.items())[:9]))['0']['audit'] is None
    pred_before=ai.predict(pool)
    assert {'Random forest','Gradient boost'} <= pred_before['0']['audit']['scores'].keys()
    pool['0'][-1]=10000
    pred_after=ai.predict(pool)
    for key in pool:
        for field in ('predicted','scores'):
            assert pred_before[key]['audit'][field]==pred_after[key]['audit'][field]
    from unittest.mock import patch
    from cryptography.hazmat.primitives.asymmetric import rsa
    from types import SimpleNamespace
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    with patch.object(app,'client','test.apps.googleusercontent.com'),patch.object(app.keys,'get_signing_key_from_jwt',return_value=SimpleNamespace(key=key.public_key())):
        c=TestClient(app.app,headers={'X-Stock':'1'})
        payload=dict(sub='test-sub',aud=app.client,iss='https://accounts.google.com',exp=int(time.time())+200,iat=int(time.time()))
        def signed(**changes):
            return post(c,'google',credential=app.jwt.encode({**payload,**changes},key,algorithm='RS256'))
        assert signed(aud='different').status_code==401
        assert signed(exp=1).status_code==401
        assert signed(iss='invalid').status_code==401
        assert signed().json()['items']==[]
        assert post(c,'add',name='LoginTest',cost=50,price=90,qty=5,minimum=1).is_success
        post(c,'logout')
        assert signed().json()['items'][0]['name']=='LoginTest'
    print('Local signed token and shop isolation checks passed')
    from datetime import date,timedelta
    csv_data='date,product,units\n'+''.join(f'{date.today()-timedelta(days=84-j)},Rice,{j//7+1}\n' for j in range(84))
    history=post(a,'benchmark',data=encoded(csv_data.encode())).json()
    assert history['rows'][0]['audit']['actual']==84
    assert '₹6.00' in post(a,'ask',message='Sales today').json()['title']
    print('Separate CSV evaluation passed')
    assert retail.plan(fixture,1,dict(budget=6000,change=50,mode='margin'))['rows'][0]['scenario']==21
    team=[]
    for role in ['Cashier','Accountant','Manager']:
        credentials=dict(email=role+'@example.org',password='staff-pass-678')
        members=post(a,'staff',job=role,**credentials).json()['staff']
        staff=TestClient(app.app,headers={'X-Stock':'1'})
        s=post(staff,'login',**credentials).json()
        assert s['role']==role and s['shop']=='Test'
        assert post(staff,'staff',job=role,**credentials).status_code==403
        team.append(staff)
    cashier,accountant,manager=team
    assert 'cost' not in post(cashier,'state').json()['items'][0]
    assert post(cashier,'export').status_code==403
    assert post(accountant,'restock',id=int(x),qty=1).status_code==403
    assert post(manager,'restock',id=int(x),qty=1).is_success
    assert post(cashier,'sale',cart={x:1},ref='offline',identity='other').status_code==409
    assert post(cashier,'sale',cart={x:1},ref='offline',prices={x:1}).status_code==400
    for _ in range(2):
        assert len(post(cashier,'sale',cart={x:1},ref='offline',prices={x:150}).json()['sales'])==1
    mid=next(m['member'] for m in members if m['job']=='Cashier')
    assert post(b,'access',member=mid).status_code==400
    assert post(a,'access',member=mid).is_success
    assert 'shop' not in post(cashier,'state').json()
    assert post(manager,'password',currentPassword='staff-pass-678',newPassword='replacement987').is_success
    assert post(a,'outlook',city='').is_success
    assert post(a,'explain',consent=False).status_code==400
    print('Staff, scenario, offline replay and permissions passed')
    import json
    evidence=a.get('/benchmark.json').json()
    sample=evidence['items']
    assert len(sample)==50
    for key in ['predicted','baseline']:
        errors=sum(abs(x['audit'][key]-x['weekly'][-1]) for x in sample)
        assert abs(errors/sum(x['weekly'][-1] for x in sample)-evidence['metrics'][key]['wape'])<1e-8
    print('Benchmark totals verified')
    import io,openpyxl,restore
    from cryptography.exceptions import InvalidTag
    def ok(path,**d):
        r=post(b,path,**d)
        assert r.is_success,(path,r.text[:120])
        return r.json()
    p=next(x for x in ok('add',name='Sample',cost=800,price=1500,qty=10,minimum=3)['items'] if x['name']=='Sample')
    pid=p['id']
    ok('batch',ref='ba',id=pid,batch='2',qty=2,cost=850,expiry='2030-02-01')
    assert post(a,'delete',ref='unauthorized',id=pid).status_code==400
    customer=next(x for x in ok('contact',name='Anvesha Sengar',kind='customer')['contacts'] if x['name']=='Anvesha Sengar')['id']
    cart={str(pid):1}
    s=ok('sale',cart=cart,ref='sample',person=customer,advance=400,gst=500,method='UPI',discount=100)['sales'][0]
    assert (s['total'],s['profit'],s['settlement']['due'])==(1470,600,1070)
    assert post(b,'refund',ref='no',id=s['id'],expected=1470).status_code==400
    ok('payment',person=customer,amount=1070,ref='received')
    assert '₹0.00' in ok('ask',message='Anvesha se kitne paise lene hain?')['title']
    assert ok('ask',message='Sabse profitable product?')['rows']
    sheet=openpyxl.load_workbook(io.BytesIO(post(b,'export',type='sales',xlsx=True).content)).active
    assert [sheet.cell(2,i).value for i in (9,10,15)]==[14.7,0,14.7]
    sale=ok('sale',cart={str(pid):2},ref='return',method='Cash')['sales'][0]
    for _ in range(2):
        assert ok('refund',id=sale['id'],expected=3000,line=0,units=1,ref='once')['sales'][0]['total']==1500
    assert ok('refund',id=sale['id'],expected=1500,ref='cancel')['sales'][0]['total']==0
    supplier=next(x for x in ok('contact',name='Warehouse',kind='supplier')['contacts'] if x['name']=='Warehouse')['id']
    ok('purchase',person=supplier,ref='inv',invoiceNo='A1',paid=200,product=pid,units=1,cost=800)
    ok('supplierPay',person=supplier,ref='pay',paid=600)
    assert post(b,'supplierPay',person=supplier,ref='over',paid=1).status_code==400
    ok('expense',label='Rent',amount=1000,ref='rent')
    path=Path(folder)/'backup';dest=Path(folder)/'restored.sqlite'
    path.write_bytes(post(b,'backup',password='testbackup-only').content)
    try:restore.restore(path,dest,'wrong')
    except InvalidTag:pass
    else:assert False
    restore.restore(path,dest,'testbackup-only')
    with app.closing(app.sqlite3.connect(dest)) as conn:
        assert conn.execute('SELECT count(*) FROM users').fetchone()[0]==1
        assert not conn.execute('SELECT * FROM sessions').fetchall()
        assert conn.execute('SELECT qty FROM items WHERE id=?',(pid,)).fetchone()[0]==10
    code=ok('recovery',password='testonly123')['code']
    credentials=dict(code=code,email='test1@example.org',password='changed-pass')
    assert ok('recover',**credentials)['reset']
    assert post(b,'recover',**credentials).status_code==400
    assert 'identity' not in ok('state')
    print('Payments, export, stock reversals, supplier balance, backup and recovery passed')
