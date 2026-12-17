"""Start the local app and wait for a healthy response before opening the browser."""
import threading,time,webbrowser,socket
from urllib.request import build_opener,ProxyHandler
import uvicorn
url='http://localhost:8000'
def ready():
    opener=build_opener(ProxyHandler({}))
    for _ in range(120):
        try:
            with opener.open(url+'/health',timeout=1) as r:
                if r.status==200:
                    webbrowser.open(url)
                    return
        except OSError:
            time.sleep(.5)

if __name__=='__main__':
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',8000))==0:
            raise SystemExit('Port 8000 is busy. Close any previous StockSense window first.')
    threading.Thread(target=ready,daemon=True).start()
    uvicorn.run('app:app',host='127.0.0.1',port=8000)
