import pytest
from gateway.network_db import connect

@pytest.mark.parametrize('host', ['localhost','127.0.0.1','169.254.169.254','::1','192.0.2.10'])
def test_unapproved_network_target(host, monkeypatch):
    monkeypatch.setenv('BYODB_ALLOWED_IPS','')
    with pytest.raises(ValueError):
        with connect({'host':host}, None):
            pytest.fail('unapproved host opened')
