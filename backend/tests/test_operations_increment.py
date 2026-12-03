import pytest
from gateway.platform_db import PlatformDB
from gateway.operations import create, list_records, run_workflow, execute, reserve, QuotaExceeded
from gateway.semantic_validation import validate_semantic

def test_tenant_records(tmp_path):
    db=PlatformDB(tmp_path/'control.db')
    t=db.create_tenant('Other','other','other')['id']
    create(db,1,'owner','indicator','Coverage',{'actual':75,'target':100})
    assert list_records(db,1,'indicator')[0]['achievement_pct']==75
    assert list_records(db,t,'indicator')==[]
    with pytest.raises(ValueError): create(db,1,'owner','indicator','Invalid',{'actual':1,'target':0})

def test_workflow(tmp_path):
    db=PlatformDB(tmp_path/'control.db')
    t=db.create_tenant('Other','other','other')['id']
    nodes=[{'id':'b','type':'threshold','depends_on':['a'],'value':2},{'id':'a','type':'constant','depends_on':[],'value':3}]
    rid=create(db,1,'owner','workflow','Test',{'nodes':nodes})
    assert run_workflow(db,1,'owner',rid)['trace'][-1]['output'] is True
    with pytest.raises(KeyError): run_workflow(db,t,'other',rid)
    with pytest.raises(ValueError): execute([{'id':'a','type':'sum','depends_on':['a'],'value':0}])

def test_quota(tmp_path):
    db=PlatformDB(tmp_path/'control.db')
    t=db.create_tenant('Other','other','other')['id']
    for _ in range(5): reserve(db,1,20)
    with pytest.raises(QuotaExceeded): reserve(db,1)
    assert reserve(db,t)['used']==1

def test_semantic():
    assert validate_semantic('tables: []')=={'tables':[]}
    for bad in ['[]','x: &a [1]\ny: *a','x: !!python/object:object {}']:
        with pytest.raises(ValueError): validate_semantic(bad)
