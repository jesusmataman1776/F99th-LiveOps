"""Read-only Foothold save discovery and public campaign snapshot parser.

Never execute mission Lua; never modify a mission, save or status file.
"""
import math
import re
import time
import zipfile
from functools import lru_cache
from pathlib import Path

LIMIT = 16 * 1024 * 1024
MAX_ZONES = 512
MAX_LINKS = 2048
BLOCK = re.compile(r'^zonePersistance\["(zones|connections|zonesDetails)"\]\[("[^"\r\n]{1,100}"|\d+)\] = \{\n(.*?)^}$', re.M | re.S)
HEADER = re.compile(r'^zonePersistance\["(zones|connections|zonesDetails)"\]\[', re.M)
FOOTHOLD = re.compile(r'(?:^|[^a-z0-9])foothold(?:[^a-z0-9]|$)', re.I)
SAFE_BASE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_. -]{0,99}')
LIVE_STATES = ('Running', 'Paused')


def mission_name(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 200:
        return None
    value = value.replace('\\', '/').rsplit('/', 1)[-1]
    return value[:-4] if value.lower().endswith('.miz') else value


def is_foothold(value):
    name = mission_name(value)
    return bool(name and FOOTHOLD.search(name))


def field(body, key, pattern, indent=2):
    match = re.search(r'^ {%d}\["%s"\]=(%s),$' % (indent, key, pattern), body, re.M)
    if not match:
        raise ValueError(key)
    return match[1]


@lru_cache(maxsize=32)
def archive_config(path, modified, size):
    """Read the declared theatre and literal save basenames in bounded Lua text."""
    with zipfile.ZipFile(path) as archive:
        def read(member, limit):
            if member.file_size > limit:
                raise ValueError('Oversized mission member')
            return archive.read(member).decode('utf-8-sig')
        mission = read(archive.getinfo('mission'), 32_000_000)
        terrains = set(re.findall(r'\["theatre"\]\s*=\s*"([A-Za-z0-9 _-]{1,80})"', mission))
        if len(terrains) != 1:
            raise ValueError('Ambiguous theatre')
        candidates = set()
        suffixes = set()
        for member in archive.infolist():
            if not member.filename.lower().endswith('.lua') or member.file_size > 1_000_000:
                continue
            source = read(member, 1_000_000)
            for line in source.splitlines():
                if not re.match(r'^\s*(?:local\s+)?(?:FootholdSaveBaseName|footholdSaveEraBaseName)\s*=', line):
                    continue
                for literal in re.findall(r"""['"]([^'"]{1,100})['"]""", line):
                    if SAFE_BASE.fullmatch(literal) and 'foothold' in literal.casefold():
                        candidates.add(literal.casefold())
                    elif literal in ('Pvp', '_mission'):
                        suffixes.add(literal.casefold())
        # Some missions append a PvP or dynamic-campaign suffix at runtime.
        candidates |= {base + suffix for base in candidates for suffix in suffixes}
        if not candidates:
            raise ValueError('Unsupported Foothold save declaration')
        return terrains.pop(), frozenset(candidates)


def configuration(roots, mission):
    configs = set()
    for root in roots:
        for path in Path(root).rglob('*.miz'):
            if path.stem.casefold() != mission.casefold():
                continue
            stat = path.stat()
            configs.add(archive_config(str(path), stat.st_mtime_ns, stat.st_size))
    if len(configs) != 1:
        raise ValueError('Active archive missing or ambiguous')
    return configs.pop()


def parse(data, saved, status, terrain):
    data = data.replace('\r\n', '\n')
    if not data.startswith("zonePersistance = {}") or not data.rstrip().endswith(('}', *'0123456789')):
        raise ValueError("Incomplete save")
    details, zones, links = {}, {}, []
    blocks = BLOCK.findall(data)
    if len(blocks) != len(HEADER.findall(data)):
        raise ValueError('Incomplete campaign records')
    for kind, key, body in blocks:
        name = key.strip('"')
        if kind == 'zonesDetails':
            if name in details:
                raise ValueError('Duplicate zone details')
            details[name] = field(body, 'hidden', 'true|false') == 'true'
        elif kind == 'connections':
            links.append([field(body, k, r'"[^"\n]{1,100}"').strip('"') for k in ('from', 'to')])
        else:
            if name in zones:
                raise ValueError('Duplicate zone')
            side = int(field(body, 'side', '[012]'))
            active = field(body, 'active', 'true|false') == 'true'
            lat, lon = [float(field(body, k, r'-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?', 4)) for k in ('latitude', 'longitude')]
            if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError('Invalid coordinates')
            zones[name] = dict(name=name, lat=round(lat, 5), lon=round(lon, 5),
                               side=side if active else -1, level=int(field(body, 'level', r'\d+')))
    if not 1 <= len(zones) <= MAX_ZONES or zones.keys() != details.keys() or not 1 <= len(links) <= MAX_LINKS:
        raise ValueError("Unexpected save layout")
    visible = {k for k in zones if not details[k]}
    if not visible:
        raise ValueError('No public zones')
    return dict(saved=int(saved), state=status['mission_state'],
                mission=mission_name(status['mission']), terrain=terrain,
                counts=[sum(z['side'] == i for z in zones.values()) for i in (2, 1, 0, -1)],
                zones=[z for k,z in zones.items() if k in visible],
                links=[pair for pair in links if set(pair) <= visible])


def snapshot(profile, status, roots=None):
    if not profile or not status or status.get('mission_state') not in LIVE_STATES or not is_foothold(status.get('mission')):
        return None
    try:
        missions = Path(profile) / 'Missions'
        saves = (missions / 'Saves').resolve()
        terrain, candidates = configuration(roots or (missions,), mission_name(status['mission']))
        if status.get('terrain') and status['terrain'].casefold() != terrain.casefold():
            return None
        # Foothold writes the exact active save path to this marker. Never
        # choose a save by recency or infer its era from the mission filename.
        marker = saves / 'foothold.status'
        marker_stat = marker.stat()
        if not 0 < marker_stat.st_size <= 2048:
            return None
        raw = marker.read_text(encoding='utf-8-sig').strip()
        path = Path(raw)
        if not path.is_absolute() or path.parent.resolve() != saves or path.resolve().parent != saves:
            return None
        if path.suffix.lower() != '.lua' or path.stem.casefold() not in candidates:
            return None
        before = path.stat()
        now = time.time()
        if not 0 < before.st_size <= LIMIT or before.st_mtime > now + 60:
            return None
        if abs(marker_stat.st_mtime - before.st_mtime) > 180:
            return None
        # Avoid accepting a save from a previous mission session. The elapsed
        # value is supplied by fresh server status, not user/client input.
        elapsed = status.get('mission_elapsed_seconds')
        if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0:
            return None
        if before.st_mtime < now - elapsed - 180:
            return None
        with path.open('rb') as stream:
            data = stream.read(LIMIT + 1)
        if (len(data) != before.st_size or before.st_mtime_ns != path.stat().st_mtime_ns
                or marker_stat.st_mtime_ns != marker.stat().st_mtime_ns):
            return None
        return parse(data.decode('utf-8-sig'), before.st_mtime, status, terrain)
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile, RuntimeError):
        return None
