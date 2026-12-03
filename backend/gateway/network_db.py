"""Restricted network database adapters. Explicit deployment IP allowlist, verified TLS, read-only sessions."""
import ipaddress
import os
from contextlib import contextmanager
from gateway.secrets import SecretBox

@contextmanager
def connect(row, settings):
    # Literal addresses avoid DNS rebinding. Deployment operator approves every destination.
    ip = str(ipaddress.ip_address(row['host']))
    approved = {x.strip() for x in os.getenv('BYODB_ALLOWED_IPS', '').split(',') if x.strip()}
    addr = ipaddress.ip_address(ip)
    if ip not in approved or addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified:
        raise ValueError('Database IP is not approved by the deployment operator')
    ca = os.getenv('BYODB_CA_FILE')
    if not ca: raise ValueError('Configure BYODB_CA_FILE for verified TLS')
    password = SecretBox(settings.secrets_key).decrypt(row['encrypted_secret'])
    timeout = max(1, min(30, int(settings.tenant_query_timeout_seconds)))
    if row['type'] == 'postgres':
        import psycopg
        db = psycopg.connect(host=ip, hostaddr=ip, port=row['port'] or 5432, dbname=row['database_name'], user=row['username'], password=password, sslmode='verify-full', sslrootcert=ca, connect_timeout=timeout, options=f'-c default_transaction_read_only=on -c search_path=public -c statement_timeout={timeout*1000}')
    elif row['type'] == 'mysql':
        import pymysql
        db = pymysql.connect(host=ip, port=row['port'] or 3306, database=row['database_name'], user=row['username'], password=password, ssl_ca=ca, ssl_verify_cert=True, ssl_verify_identity=True, connect_timeout=timeout, read_timeout=timeout, write_timeout=timeout, autocommit=False)
    else: raise ValueError('Unsupported database')
    try:
        with db.cursor() as cur:
            if row['type'] == 'mysql':
                cur.execute('SET SESSION MAX_EXECUTION_TIME = %s', (timeout*1000,))
            cur.execute('START TRANSACTION READ ONLY')
        yield db
    finally:
        db.close()

def inspect_schema(row, settings):
    with connect(row, settings) as db, db.cursor() as cur:
        if row['type']=='postgres':
            cur.execute("SELECT table_name,column_name,data_type FROM information_schema.columns WHERE table_schema='public' ORDER BY table_name,ordinal_position LIMIT 5000")
        else:
            cur.execute('SELECT TABLE_NAME,COLUMN_NAME,DATA_TYPE FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME,ORDINAL_POSITION LIMIT 5000')
        tables={}
        for table,column,typ in cur.fetchall():
            tables.setdefault(table,[]).append({'name':column,'type':typ,'sensitive':any(x in column.lower() for x in ('nid','phone','email','password','secret'))})
        return [{'name':t,'columns':c} for t,c in tables.items()]

def run_projection(row, settings, sql, tables, policy):
    # Deliberately narrow first adapter: explicit single-table column projection only.
    import sqlglot
    from sqlglot import exp
    from composer.db.sqlguard import check
    dialect=row['type']; check(sql,dialect)
    root=sqlglot.parse_one(sql,read=dialect)
    if not isinstance(root,exp.Select) or any(k not in ('expressions','from','from_','limit') and v for k,v in root.args.items()):
        raise ValueError('Network preview supports explicit single-table SELECT only')
    source=root.args.get('from') or root.args.get('from_')
    table=source.this if source else None
    if not isinstance(table,exp.Table) or table.db or table.catalog or table.alias or not isinstance(table.this,exp.Identifier): raise ValueError('Invalid table')
    if table.name not in tables or not policy: raise ValueError('Table not granted')
    cols=[]
    for col in root.expressions:
        if not isinstance(col,exp.Column) or col.table or not isinstance(col.this,exp.Identifier) or col.name not in policy.get(table.name,[]): raise ValueError('Column not granted')
        cols.append(col.name)
    if not cols or len(set(cols))!=len(cols): raise ValueError('Explicit unique columns required')
    cap=settings.tenant_query_rows
    limit=root.args.get('limit')
    if limit:
        val=limit.expression
        if not isinstance(val,exp.Literal) or val.is_string or not str(val.this).isdigit(): raise ValueError('Invalid limit')
        cap=min(cap,int(val.this))
    quote='"' if dialect=='postgres' else '`'
    def q(s): return quote+s.replace(quote,quote*2)+quote
    qualified=('"public".' if dialect=='postgres' else q(row['database_name'])+'.')+q(table.name)
    statement='SELECT '+','.join(map(q,cols))+' FROM '+qualified+' LIMIT '+str(cap)
    with connect(row,settings) as db, db.cursor() as cur:
        cur.execute(statement)
        return cols,[dict(zip(cols,r)) for r in cur.fetchmany(cap)]
