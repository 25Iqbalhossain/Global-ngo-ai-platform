import asyncio
import sqlite3
import httpx
import pytest
from gateway.connected_reports import compile_report
from gateway.adapters.web_search import ApifyProvider, build_provider
from gateway.config import PlatformSettings
from gateway.integrations.apify import ApifyError, ApifyService

POLICY={'projects':['district','budget','id']}

def test_grouped_report_executes():
    db=sqlite3.connect(':memory:')
    db.executescript("CREATE TABLE projects(id int,district text,budget int); INSERT INTO projects VALUES(1,'A',10),(2,'A',20),(3,'B',5);")
    sql=compile_report('sqlite',POLICY,{'table':'projects','operation':'sum','column':'budget','group_by':'district'},500)
    assert dict(db.execute(sql).fetchall())=={'A':30,'B':5}
    db.close()

@pytest.mark.parametrize('change',[{'table':'other'},{'column':'password'},{'operation':'delete'},{'group_by':'hidden'},{'sql':'DROP TABLE projects'}])
def test_invalid_plan(change):
    with pytest.raises(ValueError): compile_report('postgres',POLICY,{'table':'projects','operation':'sum','column':'budget','group_by':'district',**change},10)

def test_apify_mock():
    def handler(request):
        assert request.url.host=='api.apify.com'
        assert request.headers['authorization']=='Bearer test-token'
        return httpx.Response(200,json=[{'organicResults':[{'url':'https://example.org','title':'Example','description':'Evidence'},{'url':'javascript:bad','title':'Bad'}]}])
    provider=ApifyProvider('test-token',transport=httpx.MockTransport(handler))
    hits=asyncio.run(provider.search('NGO research',5))
    assert len(hits)==1 and hits[0].title=='Example'

def test_no_token_no_provider():
    assert build_provider(PlatformSettings(_env_file=None,web_search_provider='apify',apify_token='')) is None

def test_apify_cost_limit_is_validated():
    with pytest.raises(ApifyError, match='at least \\$0.50'):
        ApifyService('test-token', max_total_charge_usd=0.10)

def test_apify_cost_limit_and_cache_prevent_duplicate_calls():
    calls = []
    def handler(request):
        calls.append(request)
        assert request.url.params['maxTotalChargeUsd'] == '0.50'
        return httpx.Response(200, json=[{'organicResults':[{'url':'https://example.org','title':'Example','description':'Evidence'}]}])
    service = ApifyService('test-token', max_total_charge_usd=0.50, cache_ttl_seconds=3600,
                           transport=httpx.MockTransport(handler))
    first = asyncio.run(service.search('same query', 5))
    second = asyncio.run(service.search('same query', 5))
    assert first == second and len(calls) == 1
