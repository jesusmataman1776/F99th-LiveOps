"""Bounded, mission-aware campaign feeds. Never forward raw relay responses."""
import json
import math
import threading
import time
from urllib.parse import urljoin
from urllib.request import build_opener, ProxyHandler
import world_feed
from relay import foothold

_lock = threading.Lock()
_until = 0
_cached = None
_identity = None


def public(data):
    if not isinstance(data, dict) or data.get('state') not in foothold.LIVE_STATES:
        raise ValueError('Inactive campaign')
    counts = data['counts']
    if not isinstance(counts, list) or len(counts) != 4 or any(type(n) is not int or n < 0 for n in counts) or not 1 <= sum(counts) <= foothold.MAX_ZONES:
        raise ValueError('Invalid counts')
    saved = data['saved']
    if type(saved) is not int or not 0 < saved <= time.time()+60:
        raise ValueError('Invalid save time')
    mission, terrain = data['mission'], data['terrain']
    if not foothold.is_foothold(mission) or not isinstance(terrain, str) or not 1 <= len(terrain) <= 80 or not all(c.isprintable() for c in mission+terrain):
        raise ValueError('Invalid campaign identity')
    zones = []
    names = set()
    if not isinstance(data['zones'], list) or not 1 <= len(data['zones']) <= sum(counts):
        raise ValueError('Invalid zones')
    for z in data['zones']:
        name = z['name']
        if not isinstance(name,str) or not 1 <= len(name) <= 100 or name in names or not all(c.isprintable() for c in name):
            raise ValueError('Invalid zone name')
        if not (type(z['lat']) in (int, float) and type(z['lon']) in (int, float)
                and math.isfinite(z['lat']) and math.isfinite(z['lon'])
                and -90 <= z['lat'] <= 90 and -180 <= z['lon'] <= 180 and type(z['level']) is int
                and type(z['side']) is int and -1 <= z['side'] <= 2):
            raise ValueError('Invalid zone')
        names.add(name)
        zones.append({k:z[k] for k in ('name','side','level','lat','lon')})
    if any(sum(z['side'] == side for z in zones) > n for side,n in zip((2,1,0,-1),counts)):
        raise ValueError('Inconsistent counts')
    if not isinstance(data['links'], list) or len(data['links']) > foothold.MAX_LINKS:
        raise ValueError('Invalid links')
    links = []
    for pair in data['links']:
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) and v in names for v in pair):
            raise ValueError('Invalid link')
        links.append(pair)
    return dict(saved=saved, state=data['state'], counts=counts, zones=zones, links=links, mission=mission, terrain=terrain)


def active(status):
    return bool(status and (status.get('connected') is True or status.get('status_live') is True)
                and status.get('mission_state') in foothold.LIVE_STATES and foothold.is_foothold(status.get('mission')))


def current(site, local_status, roots):
    global _until, _cached, _identity
    status = local_status if site == 'georgia' else world_feed.current()
    if not active(status):
        return None
    mission = foothold.mission_name(status['mission'])
    if site == 'georgia':
        try:
            return public(foothold.snapshot(roots[0].parent, status, roots))
        except (ValueError, TypeError, KeyError, OverflowError):
            return None
    if site != 'pennsylvania' or not world_feed.PA_URL:
        return None
    identity = (mission.casefold(), status.get('terrain'), status.get('mission_state'))
    with _lock:
        if identity != _identity or time.monotonic() >= _until:
            _identity = identity
            try:
                url = urljoin(world_feed.PA_URL, '/api/campaign')
                with build_opener(ProxyHandler({}), world_feed.NoRedirect()).open(url, timeout=3) as response:
                    raw = response.read(250001)
                snapshot = public(json.loads(raw)) if len(raw) <= 250000 else None
                if (not snapshot or snapshot['mission'].casefold() != identity[0]
                        or (identity[1] and snapshot['terrain'].casefold() != identity[1].casefold())
                        or snapshot['state'] != identity[2]):
                    snapshot = None
                _cached = snapshot
            except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
                _cached = None
            _until = time.monotonic()+5
        return _cached
