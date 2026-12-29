"""Small compatibility layer for the fixed queries in app.py."""
import os,sqlite3
url=os.getenv("STOCKSENSE_POSTGRES","")
if url:
    import psycopg
    class Row(dict):
        def __getitem__(self,key):
            if isinstance(key,int): return tuple(self.values())[key]
            return super().__getitem__(key)
    def factory(cur):
        names=[c.name for c in cur.description or []]
        return lambda values:Row(zip(names,values))
    class PG:
        def __init__(self): self.c=psycopg.connect(url,row_factory=factory,connect_timeout=8)
        def close(self): self.c.close()
        def commit(self): self.c.commit()
        def __enter__(self): return self
        def __exit__(self,t,*_):
            if t:self.c.rollback()
            else:self.commit()
        def executescript(self,s):
            for sql in s.split(';'):
                if sql.strip(): self.execute(sql.replace('id INTEGER PRIMARY KEY','id BIGSERIAL PRIMARY KEY').replace('INTEGER','BIGINT').replace(' COLLATE NOCASE',''))
            self.execute('CREATE UNIQUE INDEX IF NOT EXISTS item_names ON items(u,lower(name))')
            self.execute('CREATE UNIQUE INDEX IF NOT EXISTS contact_names ON contacts(u,kind,lower(name))')
        def execute(self,sql,args=()):
            if sql=='BEGIN IMMEDIATE':return
            if sql.startswith('pragma'):
                sql="SELECT ordinal_position,column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='items'"
            if 'INSERT OR IGNORE' in sql:
                sql=sql.replace('INSERT OR IGNORE','INSERT')+' ON CONFLICT DO NOTHING'
            try:return self.c.execute(sql.replace('?','%s'),args)
            except psycopg.IntegrityError as e:raise sqlite3.IntegrityError from e
