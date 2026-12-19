"""Read only the public fields in a Foothold Syria Extended PvE snapshot."""
import re
import time

SAVE = "footholdSyria_Extended_0.1.lua"
LIMIT = 16 * 1024 * 1024
BLOCK = re.compile(r'^zonePersistance\["(zones|connections|zonesDetails)"\]\[("[^"\r\n]{1,100}"|\d+)\] = \{\n(.*?)^}$', re.M | re.S)


def field(body, key, pattern, indent=2):
    match = re.search(r'^ {%d}\["%s"\]=(%s),$' % (indent, key, pattern), body, re.M)
    if not match:
        raise ValueError(key)
    return match[1]


def parse(data, saved, status):
    # This revision has 76 records, including disabled objectives.
    data = data.replace('\r\n', '\n')
    if not data.startswith("zonePersistance = {}") or not data.rstrip().endswith(('}', *'0123456789')):
        raise ValueError("Incomplete save")
    details, zones, links = {}, {}, []
    for kind, key, body in BLOCK.findall(data):
        name = key.strip('"')
        if kind == 'zonesDetails':
            details[name] = field(body, 'hidden', 'true|false') == 'true'
        elif kind == 'connections':
            links.append([field(body, k, r'"[^"\n]{1,100}"').strip('"') for k in ('from', 'to')])
        else:
            side = int(field(body, 'side', '[012]'))
            active = field(body, 'active', 'true|false') == 'true'
            lat, lon = [float(field(body, k, r'-?\d+(?:\.\d+)?', 4)) for k in ('latitude', 'longitude')]
            if not (25 < lat < 45 and 25 < lon < 50):
                raise ValueError('coordinates')
            zones[name] = dict(name=name, lat=round(lat, 5), lon=round(lon, 5),
                               side=side if active else -1, level=int(field(body, 'level', r'\d+')))
    if len(zones) != 76 or zones.keys() != details.keys() or not links:
        raise ValueError("Unexpected Syria save layout")
    visible = {k for k in zones if not details[k]}
    state = 'Offline'
    if status:
        state = 'Other mission'
        if re.fullmatch(r'Foothold_SYRIA_EXTENDED_6\.6\.0(?:\.miz)?', str(status.get('mission')), re.I):
            state = status.get('mission_state')
            if state not in ('Running', 'Paused'):
                state = 'Offline'
    return dict(saved=int(saved), state=state,
                counts=[sum(z['side'] == i for z in zones.values()) for i in (2, 1, 0, -1)],
                zones=[z for k,z in zones.items() if k in visible],
                links=[pair for pair in links if set(pair) <= visible])


def snapshot(profile, status):
    if not profile:
        return None
    path = profile / 'Missions' / 'Saves' / SAVE
    try:
        before = path.stat()
        if before.st_size > LIMIT or before.st_mtime > time.time()+60:
            return None
        with path.open('rb') as stream:
            data = stream.read(LIMIT+1)
        if len(data) != before.st_size or before.st_mtime_ns != path.stat().st_mtime_ns:
            return None
        return parse(data.decode('utf-8-sig'), before.st_mtime, status)
    except (OSError, ValueError):
        return None

