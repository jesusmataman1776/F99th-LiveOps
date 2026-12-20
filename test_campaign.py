import json
import tempfile
import time
import threading
import unittest
import zipfile
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError

import app
import campaign_feed
from relay import pennsy_feed, foothold

SYRIA = 'Foothold_SYRIA_EXTENDED_6.6.0'
CA = 'F99th_Foothold_CA_6.7.5_Coldwar'


def fixture(count=76, lat=35, lon=36):
    rows = ['zonePersistance = {}']
    for i in range(count):
        rows.append(f'''zonePersistance["zones"]["Z{i}"] = {{
  ["side"]={i%3},
  ["active"]={"false" if i == 0 else "true"},
  ["level"]=2,
  ["lat_long"]={{
    ["latitude"]={lat},
    ["longitude"]={lon},
  }},
}}
zonePersistance["zonesDetails"]["Z{i}"] = {{
  ["hidden"]={"true" if i == count-1 else "false"},
}}''')
    for i in (1,count-1):
        rows.append(f'''zonePersistance["connections"][{i}] = {{
  ["to"]="Z{i}",
  ["from"]="Z0",
}}''')
    rows.append('zonePersistance["players"]["private-id"] = {}')
    return '\n'.join(rows)


def campaign(root, mission, terrain, base, count, lat=35, lon=36):
    saves = root/'Missions'/'Saves'
    saves.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(root/'Missions'/(mission+'.miz'),'w') as z:
        z.writestr('mission',f'["theatre"] = "{terrain}"')
        z.writestr('l10n/DEFAULT/setup.lua',f"FootholdSaveBaseName = '{base}'\n")
    path = saves/(base+'.lua')
    path.write_text(fixture(count,lat,lon),encoding='utf-8')
    (saves/'foothold.status').write_text(str(path),encoding='utf-8')
    return path


def status(mission, terrain, state='Running'):
    return dict(mission=mission,terrain=terrain,mission_state=state,mission_elapsed_seconds=3600,
                connected=True,status_live=True)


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
            foothold.parse(fixture()[:1000],1,status(SYRIA,'Syria'),'Syria')

    def test_pipeline_and_switch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            syria = campaign(root,SYRIA,'Syria','footholdSyria_Extended_0.1',76)
            current = status(SYRIA,'Syria','Paused')
            (root/'server_status.json').write_text(json.dumps(current))
            with (patch.object(pennsy_feed,'SAVED_GAMES',root),
                  serve(pennsy_feed.create_handler(root,{'127.0.0.1'})) as pa,
                  patch.object(app.world_feed,'PA_URL',pa+'/api/pilots'),
                  patch.object(app.world_feed,'current',side_effect=lambda:current),
                  patch.object(campaign_feed,'_until',0),
                  patch.object(campaign_feed,'_cached',None),
                  patch.object(campaign_feed,'_identity',None),
                  serve(app.Handler) as ga):
                for route in ('/','/briefings','/campaign','/campaign.html','/campaign.js','/campaign.css','/health'):
                    with urlopen(ga+route) as res:
                        self.assertEqual(res.status,200)
                        res.read()
                with urlopen(ga+'/api/campaign') as res:
                    data = json.load(res)
                self.assertEqual(data['state'],'Paused')
                self.assertEqual(data['mission'],SYRIA)
                self.assertEqual(data['counts'],[25,25,25,1])
                self.assertEqual(data['links'],[['Z0','Z1']])
                self.assertNotIn('Z75',json.dumps(data))
                self.assertNotIn('private-id',json.dumps(data))
                self.assertEqual(syria.read_text(),fixture())
                ca=campaign(root,CA,'Caucasus','FootHold_CA_v0.3',88,44,41)
                current.update(status(CA,'Caucasus'))
                (root/'server_status.json').write_text(json.dumps(current))
                with urlopen(ga+'/api/campaign?server=pennsylvania') as res:
                    data=json.load(res)
                self.assertEqual(data['terrain'],'Caucasus')
                self.assertEqual(sum(data['counts']),88)
                self.assertEqual(data['mission'],CA)
                self.assertEqual(len(data['zones']),87)
                current.update(status('Other mission','Caucasus'))
                with self.assertRaises(HTTPError) as err:
                    urlopen(ga+'/api/campaign')
                self.assertEqual(err.exception.code,503)
                self.assertEqual(ca.read_text(),fixture(88,44,41))

    def test_wrong_marker_and_stale_save(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            syria=campaign(root,SYRIA,'Syria','footholdSyria_Extended_0.1',76)
            ca=campaign(root,CA,'Caucasus','FootHold_CA_v0.3',88,44,41)
            marker=ca.parent/'foothold.status'
            marker.write_text(str(syria))
            self.assertIsNone(foothold.snapshot(root,status(CA,'Caucasus')))
            marker.write_text(str(ca))
            old=time.time()-5000
            os.utime(ca,(old,old));os.utime(marker,(old,old))
            self.assertIsNone(foothold.snapshot(root,status(CA,'Caucasus')))
            marker.write_text(str(root/'elsewhere.lua'))
            self.assertIsNone(foothold.snapshot(root,status(CA,'Caucasus')))

    def test_georgia(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);campaign(root,CA,'Caucasus','FootHold_CA_v0.3',88)
            current=status(CA,'Caucasus')
            with (patch.object(app,'MISSION_ROOTS',(root/'Missions',)),
                  patch.object(app,'_mission_telemetry',return_value=current),
                  serve(app.Handler) as ga):
                with urlopen(ga+'/api/campaign?server=georgia') as res:
                    self.assertEqual(json.load(res)['mission'],CA)
                current['mission']='Non Foothold test' # name check alone cannot find an archive
                with self.assertRaises(HTTPError) as e:
                    urlopen(ga+'/api/campaign?server=georgia')
                self.assertEqual(e.exception.code,503)

    def test_joomla_frames(self):
        with serve(app.Handler) as ga:
            for path in ('/', '/campaign', '/campaign.html', '/campaign?test=1'):
                with urlopen(ga+path) as res:
                    self.assertIsNone(res.headers.get('X-Frame-Options'))
                    self.assertIn('frame-ancestors https://f99th.com https://www.f99th.com;',res.headers['Content-Security-Policy'])
            with urlopen(ga+'/health') as res:
                self.assertEqual(res.headers['X-Frame-Options'],'DENY')

    def test_english_basemap_permissions(self):
        with serve(app.Handler) as ga:
            for path in ('/campaign', '/campaign.html', '/campaign?server=pennsylvania'):
                with urlopen(ga+path) as res:
                    csp=res.headers['Content-Security-Policy']
                    self.assertIn("https://tiles.openfreemap.org",csp)
                    self.assertIn("https://unpkg.com",csp)
                    self.assertIn("worker-src 'self' blob:",csp)
                    self.assertIn(b'basemap-status',res.read())
            for path in ('/', '/briefings', '/health'):
                with urlopen(ga+path) as res:
                    csp=res.headers['Content-Security-Policy']
                    self.assertNotIn('openfreemap.org',csp)
                    self.assertNotIn('unpkg.com',csp)

    def test_relay_acl(self):
        with serve(pennsy_feed.create_handler(Path('.'),set())) as pa:
            with self.assertRaises(HTTPError) as err:
                urlopen(pa+'/api/campaign')
            self.assertEqual(err.exception.code,403)


if __name__ == '__main__':
    unittest.main()
