import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import json
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from ngoab.config.settings import settings

host = settings.opensearch_hosts.split(',')[0] if settings.opensearch_hosts else 'https://localhost:9200'
index = settings.opensearch_index_name
auth = None
if settings.opensearch_username and settings.opensearch_password:
    auth = (settings.opensearch_username, settings.opensearch_password)

print(f'Checking {host}/{index}...')

count_url = f'{host}/{index}/_count'
res = requests.get(count_url, auth=auth, verify=False)
print('Count response:', res.json())

search_url = f'{host}/{index}/_search'
query = {
    'size': 20,
    '_source': ['source']
}
res = requests.post(search_url, auth=auth, verify=False, json=query)
data = res.json()
print('Filenames in index:')
for hit in data.get('hits', {}).get('hits', []):
    source = hit.get('_source', {})
    print('  -', source.get('source'))
