import json
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError

import app
import campaign_feed
from relay import pennsy_feed, foothold


def fixture():
    rows = ['zonePersistance = {}']
    for i in range(76):
        rows.append(f'''zonePersistance["zones"]["Z{i}"] = {{
  ["side"]={i%3},
  ["active"]={"false" if i == 0 else "true"},
  ["level"]=2,
  ["lat_long"]={{
    ["latitude"]=35,
    ["longitude"]=36,
  }},
}}
zonePersistance["zonesDetails"]["Z{i}"] = {{
  ["hidden"]={"true" if i == 75 else "false"},
}}''')
    for i in (1,75):
        rows.append(f'''zonePersistance["connections"][{i}] = {{
  ["to"]="Z{i}",
  ["from"]="Z0",
}}''')
    rows.append('zonePersistance["players"]["private-id"] = {}')
    return '\n'.join(rows)


@contextmanager
def serve(handler):
    with ThreadingHTTPServer(('127.0.0.1',0), handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield 'http://127.0.0.1:' + str(server.server_port)
        finally:
            server.shutdown()
            worker.join()


class CampaignTest(unittest.TestCase):
    def test_incomplete(self):
        with self.assertRaises(ValueError):
            foothold.parse(fixture()[:1000],1,None)

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            saves = root/'Missions'/'Saves'
            saves.mkdir(parents=True)
            path = saves/foothold.SAVE
            path.write_text(fixture(),encoding='utf-8')
            (root/'server_status.json').write_text(json.dumps(dict(
                mission='Foothold_SYRIA_EXTENDED_6.6.0', mission_state='Paused')))
            with (patch.object(pennsy_feed,'SAVED_GAMES',root),
                  serve(pennsy_feed.create_handler(root,{'127.0.0.1'})) as pa,
                  patch.object(app.world_feed,'PA_URL',pa+'/api/pilots'),
                  patch.object(campaign_feed,'_until',0),
                  patch.object(campaign_feed,'_cached',None),
                  serve(app.Handler) as ga):
                for route in ('/','/briefings','/campaign','/campaign.html','/campaign.js','/campaign.css','/health'):
                    with urlopen(ga+route) as res:
                        self.assertEqual(res.status,200)
                        res.read()
                with urlopen(ga+'/api/campaign') as res:
                    data = json.load(res)
                self.assertEqual(data['state'],'Paused')
                self.assertEqual(data['counts'],[25,25,25,1])
                self.assertEqual(data['links'],[['Z0','Z1']])
                self.assertNotIn('Z75',json.dumps(data))
                self.assertNotIn('private-id',json.dumps(data))
                self.assertEqual(path.read_text(),fixture())
                path.write_text('broken')
                campaign_feed._until = 0
                with self.assertRaises(HTTPError) as err:
                    urlopen(ga+'/api/campaign')
                self.assertEqual(err.exception.code,503)

    def test_joomla_frames(self):
        with serve(app.Handler) as ga:
            for path in ('/', '/campaign', '/campaign.html', '/campaign?test=1'):
                with urlopen(ga+path) as res:
                    self.assertIsNone(res.headers.get('X-Frame-Options'))
                    self.assertIn('frame-ancestors https://f99th.com https://www.f99th.com;',
                                  res.headers['Content-Security-Policy'])
            with urlopen(ga+'/health') as res:
                self.assertEqual(res.headers['X-Frame-Options'], 'DENY')
                self.assertIn("frame-ancestors 'none';", res.headers['Content-Security-Policy'])

    def test_relay_acl(self):
        with serve(pennsy_feed.create_handler(Path('.'),set())) as pa:
            with self.assertRaises(HTTPError) as err:
                urlopen(pa+'/api/campaign')
            self.assertEqual(err.exception.code,403)

