"""Tenant-scoped operational records, deterministic workflows and atomic query quotas.
No external execution or arbitrary expressions are permitted by this module.
"""
import json
import math
import uuid
from datetime import datetime, timezone

KINDS = {'workspace', 'programme', 'indicator', 'donor', 'workflow'}
PLANS = {'free': 100, 'community': 100, 'growth': 2000, 'enterprise': 10000, 'private_cloud': 10000}

class QuotaExceeded(Exception):
    pass

def now():
    return datetime.now(timezone.utc).isoformat()

def reserve(db, tenant, count=1):
    if type(count) is not int or not 1 <= count <= 20:
        raise ValueError('invalid usage count')
    period = now()[:7]
    with db._conn() as c:
        c.execute('BEGIN IMMEDIATE')
        plan = c.execute('SELECT plan FROM tenants WHERE id=? AND status=?', (tenant, 'active')).fetchone()
        if not plan:
            raise QuotaExceeded('inactive organization')
        limit = PLANS.get(plan[0], 100)
        row = c.execute('SELECT value FROM usage_metering WHERE tenant_id=? AND period=? AND metric=?', (tenant, period, 'query_attempts')).fetchone()
        used = row[0] if row else 0
        if used + count > limit:
            raise QuotaExceeded('monthly query quota exceeded')
        c.execute('INSERT INTO usage_metering(tenant_id,period,metric,value) VALUES(?,?,?,?) ON CONFLICT(tenant_id,period,metric) DO UPDATE SET value=excluded.value', (tenant, period, 'query_attempts', used+count))
    return {'used': used+count, 'limit': limit, 'period': period}

def validate(kind, data):
    if kind not in KINDS or not isinstance(data, dict):
        raise ValueError('invalid resource')
    if len(json.dumps(data, allow_nan=False)) > 30000:
        raise ValueError('resource too large')
    if kind == 'indicator':
        if set(data) != {'actual', 'target'}:
            raise ValueError('indicator requires actual and target')
        for v in data.values():
            if type(v) not in (int,float) or not math.isfinite(v) or v < 0 or v > 1e15:
                raise ValueError('invalid indicator value')
        if data['target'] <= 0:
            raise ValueError('target must be positive')
    if kind == 'workflow':
        order_nodes(data.get('nodes'))
    return data

def order_nodes(nodes):
    if not isinstance(nodes,list) or not 1 <= len(nodes) <= 30:
        raise ValueError('workflow needs 1–30 nodes')
    by_id = {}
    for n in nodes:
        if not isinstance(n,dict) or set(n) != {'id','type','depends_on','value'} or not isinstance(n['id'],str) or not 1 <= len(n['id']) <= 64 or n['id'] in by_id:
            raise ValueError('invalid or duplicate node')
        if n['type'] not in ('constant','sum','threshold') or not isinstance(n['depends_on'],list) or any(not isinstance(x,str) for x in n['depends_on']):
            raise ValueError('unsupported node')
        if len(set(n['depends_on'])) != len(n['depends_on']):
            raise ValueError('duplicate dependency')
        if type(n['value']) not in (int,float) or not math.isfinite(n['value']) or abs(n['value']) > 1e15:
            raise ValueError('invalid node value')
        if (n['type']=='constant' and n['depends_on']) or (n['type']=='threshold' and len(n['depends_on']) != 1) or (n['type']=='sum' and not n['depends_on']):
            raise ValueError('invalid node dependencies')
        by_id[n['id']] = n
    ordered=[]; done=set()
    while len(done)<len(by_id):
        ready=[n for n in by_id.values() if n['id'] not in done and set(n['depends_on']) <= done]
        if not ready:
            raise ValueError('cycle or missing dependency')
        for n in ready:
            ordered.append(n); done.add(n['id'])
    return ordered

def execute(nodes):
    results={}; trace=[]
    for n in order_nodes(nodes):
        inputs=[results[k] for k in n['depends_on']]
        v=n['value'] if n['type']=='constant' else sum(inputs) if n['type']=='sum' else inputs[0]>=n['value']
        results[n['id']]=v
        trace.append({'node':n['id'],'status':'completed','output':v})
    return trace

def create(db, tenant, actor, kind, name, data):
    validate(kind,data)
    rid=str(uuid.uuid4())
    with db._conn() as c:
        c.execute('INSERT INTO operational_records(id,tenant_id,kind,name,data,created_by,created_at) VALUES(?,?,?,?,?,?,?)',(rid,tenant,kind,name,json.dumps(data,allow_nan=False),actor,now()))
    return rid

def list_records(db, tenant, kind):
    if kind not in KINDS:
        raise ValueError('invalid resource type')
    with db._conn() as c:
        rows=db._rows(c.execute('SELECT id,kind,name,data,created_at FROM operational_records WHERE tenant_id=? AND kind=? ORDER BY created_at DESC LIMIT 200',(tenant,kind)))
    for row in rows:
        row['data']=json.loads(row['data'])
        if kind=='indicator':
            row['achievement_pct']=round(100*row['data']['actual']/row['data']['target'],2)
    return rows

def run_workflow(db, tenant, actor, rid):
    with db._conn() as c:
        row=c.execute('SELECT data FROM operational_records WHERE tenant_id=? AND kind=? AND id=?',(tenant,'workflow',rid)).fetchone()
        if not row:
            raise KeyError('workflow not found')
        trace=execute(json.loads(row[0])['nodes'])
        run_id=str(uuid.uuid4())
        c.execute('INSERT INTO workflow_runs(id,tenant_id,workflow_id,actor,trace,created_at) VALUES(?,?,?,?,?,?)',(run_id,tenant,rid,actor,json.dumps(trace),now()))
    return {'id':run_id,'trace':trace}
