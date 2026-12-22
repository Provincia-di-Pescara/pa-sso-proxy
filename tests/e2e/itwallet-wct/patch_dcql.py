# Il tool presenta solo una PID (wct #262): aggiunge quel vct al DCQL, nient'altro.
import json, yaml
p = '/satosa-conf/itwallet_backend.yaml'; d = yaml.safe_load(open(p)); c = d['config']
q = json.loads(c['duckle']['dcql_query']); q['credentials'][0]['meta']['vct_values'].append('urn:eudi:pid:it:1')
c['duckle']['dcql_query'] = json.dumps(q, separators=(',', ':'))
for f in c['credential_presentation_handlers']['formats']:
    if 'config' in f:
        f['config']['dcql_query'] = c['duckle']['dcql_query']; f['config']['duckle']['dcql_query'] = c['duckle']['dcql_query']
yaml.safe_dump(d, open(p, 'w'), sort_keys=False); print('patched dcql')
