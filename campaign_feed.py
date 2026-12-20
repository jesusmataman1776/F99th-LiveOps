"""Independent, bounded PA campaign cache. Never forward raw relay responses."""
import json
import math
import threading
import time
from urllib.parse import urljoin
from urllib.request import build_opener, ProxyHandler
import world_feed

_lock = threading.Lock()
_until = 0
_cached = None


def public(data):
    if not isinstance(data, dict) or data['state'] not in ('Running','Paused','Offline','Other mission'):
        raise ValueError
    counts = data['counts']
    if len(counts) != 4 or any(type(n) is not int or n < 0 for n in counts) or not 1 <= sum(counts) <= 512:
        raise ValueError
    saved = data['saved']
    if type(saved) is not int or not 0 < saved <= time.time()+60:
        raise ValueError
    zones = []
    names = set()
    for z in data['zones']:
        name = z['name']
        if not isinstance(name,str) or not 1 <= len(name) <= 100 or name in names:
            raise ValueError
        if not (type(z['lat']) in (int, float) and type(z['lon']) in (int, float)
                and math.isfinite(z['lat']) and math.isfinite(z['lon'])
                and -90 <= z['lat'] <= 90 and -180 <= z['lon'] <= 180 and type(z['level']) is int
                and type(z['side']) is int and -1 <= z['side'] <= 2):
            raise ValueError
        names.add(name)
        zones.append({k:z[k] for k in ('name','side','level','lat','lon')})
    if not 1 <= len(zones) <= sum(counts) or len(data['links']) > 512:
        raise ValueError
    links = [[a,b] for a,b in data['links'] if a in names and b in names]
    result = dict(saved=saved, state=data['state'], counts=counts, zones=zones, links=links)
    for key in ('mission', 'terrain'):
        value = data.get(key)
        if value is not None:
            if not isinstance(value, str) or not 1 <= len(value) <= 200 or any(ord(ch) < 32 for ch in value):
                raise ValueError
            result[key] = value
    return result


def current():
    global _until, _cached
    if not world_feed.PA_URL:
        return None
    with _lock:
        if time.monotonic() >= _until:
            try:
                url = urljoin(world_feed.PA_URL, '/api/campaign')
                with build_opener(ProxyHandler({}), world_feed.NoRedirect()).open(url, timeout=3) as response:
                    raw = response.read(100001)
                _cached = public(json.loads(raw)) if len(raw) <= 100000 else None
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                _cached = None
            _until = time.monotonic()+10
        return _cached

