"""Run python restore.py path/to/shop.ssbackup in a fresh local copy."""
import getpass,hashlib,sys
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def restore(source,target,password):
    data=Path(source).read_bytes()
    key=hashlib.pbkdf2_hmac('sha256',password.encode(),data[:16],600000)
    db=AESGCM(key).decrypt(data[16:28],data[28:],b'StockSense-1')
    if not db.startswith(b'SQLite format 3'):raise ValueError('Invalid database')
    with Path(target).open('xb') as f:f.write(db)

if __name__=='__main__':
    restore(sys.argv[1],Path(__file__).with_name('stock.sqlite'),getpass.getpass('Backup password: '))
    print('Run locally with owner@backup.local and your backup password. Keep the restored database private.')
