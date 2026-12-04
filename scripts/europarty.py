"""Europarty of a party in a given year, from the Europe Elects party mastersheet.

The mastersheet is read from MASTERSHEET (a CSV/TSV export of the sheet, as downloaded by the build) or,
failing that, from convert/parties.tsv (a local extract). Both layouts are understood.

  lookup(country, *names, year=None)  tries each name as abbreviation / native / English name; alliances
                                      written "A-B", "A/B", "A+B" … are split and the first member with a
                                      Europarty that year wins
  by_id(entity_id, year=None)         the Europarty of one mastersheet entity (Europe Elects Entity ID)
  known(country, name)                whether the mastersheet has the party at all (it may be unaffiliated)
"""
import csv, os, re, unicodedata

EUROPARTIES = {'PES', 'EPP', 'ALDE', 'EDP', 'EGP', 'EFA', 'PEL', 'ELA', 'ECR', 'Patriots.eu', 'ESN', 'Volt', 'PPEU',
               'ECPP', 'ECL', 'ECA', 'APF', 'DiEM25', 'Animal Politics EU'}
ISO = {'EL': 'GR', 'UK': 'GB'}          # Eurostat codes -> the mastersheet's ISO codes
# spelling variants in the sheet -> the names used for ideology colours
IDEO_FIX = {'*': '', 'Regionalist': 'Regionalism', 'Libertarian': 'Libertarianism', 'Green': 'Green politics',
            'Christian fundamentalist': 'Christian fundamentalism', 'National-conservatism': 'National conservatism'}
HERE = os.path.dirname(os.path.abspath(__file__))
_db = _ids = _ideo = _ideo_ids = None
SOURCE = None

# column names: live sheet export / local extract
COLS = {'iso': ('ISO-2', 'iso'), 'native': ('Name (Native)', 'native'), 'english': ('Name (English)', 'english'),
        'abbr': ('Abbreviation', 'abbr'), 'id': ('Europe Elects Entity ID', 'id'),
        'europarty': ('Europarty Affiliation', 'europarty'), 'ep_start': ('Europarty Start', 'ep_start'),
        'ep_end': ('Europarty End', 'ep_end'), 'ideology': ('Ideological Orientation', 'ideology')}


def norm(s):
    s = ''.join(c for c in unicodedata.normalize('NFKD', str(s or '')) if not unicodedata.combining(c)).casefold()
    return re.sub(r'[\W_]+', '', s)


def _rows():
    global SOURCE
    paths = [os.environ.get('MASTERSHEET', ''), os.path.join(HERE, '..', 'convert', 'parties.tsv')]
    for p in paths:
        if p and os.path.exists(p) and os.path.getsize(p) > 1000:
            SOURCE = p
            with open(p, encoding='utf-8-sig', newline='') as fh:
                sample = fh.read(8192); fh.seek(0)
                delim = '\t' if sample.count('\t') > sample.count(',') else ','
                lines = list(csv.reader(fh, delimiter=delim))
            # the live sheet may have rows above the header: find the row with the entity-id column
            hi = next(i for i, r in enumerate(lines[:20]) if any(c.strip() in ('Europe Elects Entity ID', 'id') for c in r))
            head = [c.strip() for c in lines[hi]]
            ix = {k: next((head.index(n) for n in names if n in head), None) for k, names in COLS.items()}
            for r in lines[hi + 1:]:
                yield {k: (r[i].strip() if i is not None and i < len(r) else '') for k, i in ix.items()}
            return
    SOURCE = None


def _load():
    global _db, _ids, _ideo, _ideo_ids
    if _db is None:
        _db, _ids, _ideo, _ideo_ids = {}, {}, {}, {}
        for r in _rows():
            ideo = re.split(r'\s*[;,/]\s*', r.get('ideology') or '')[0].strip()     # first (main) orientation
            ideo = IDEO_FIX.get(ideo, ideo)
            if ideo:
                if r['id']:
                    _ideo_ids.setdefault(r['id'], ideo)
                for k in (r['abbr'], r['native'], r['english']):
                    if norm(k):
                        _ideo.setdefault((r['iso'], norm(k)), ideo)
            ep = r['europarty'].split(';')[0].strip()
            ep = ep if ep in EUROPARTIES else ''
            entry = (ep, r['ep_start'], r['ep_end'])
            if r['id']:
                _ids.setdefault(r['id'], []).append(entry)
            for k in (r['abbr'], r['native'], r['english']):
                if norm(k):
                    _db.setdefault((r['iso'], norm(k)), []).append(entry)
    return _db


def _pick(entries, year):
    for ep, s, e in entries:
        ys, ye = re.search(r'(?:19|20)\d\d', s or ''), re.search(r'(?:19|20)\d\d', e or '')
        s = int(ys.group()) if ys else None
        e = int(ye.group()) if ye else None
        if year and ((s and year < s) or (e and year > e)):
            continue                 # affiliation not valid that year
        if ep:
            return ep
    return ''


def lookup(country, *names, year=None):
    db = _load()
    country = ISO.get(country, country)
    cands = []
    for n in names:
        if not n:
            continue
        cands.append(n)
        cands += [p for p in re.split(r'\s*(?:[-/+–,;&]|\bet\b|\bund\b|\band\b|\bi\b|\bin\b)\s*', str(n)) if p]
    for c in cands:
        e = db.get((country, norm(c)))
        if e:
            ep = _pick(e, year)
            if ep:
                return ep
    return None


def by_id(entity_id, year=None):
    _load()
    e = _ids.get(str(entity_id).strip())
    return None if e is None else _pick(e, year)


def ideology(country, *names):
    """Main ideological orientation of the first name the mastersheet knows (alliances: first member)."""
    _load()
    country = ISO.get(country, country)
    for n in names:
        if not n:
            continue
        for c in [n] + [p for p in re.split(r'\s*(?:[-/+–,;&]|\bet\b|\bund\b|\band\b|\bi\b|\bin\b)\s*', str(n)) if p]:
            v = _ideo.get((country, norm(c)))
            if v:
                return v
    return ''


def ideology_by_id(entity_id):
    _load()
    return _ideo_ids.get(str(entity_id).strip(), '')


def known(country, name):
    return (ISO.get(country, country), norm(name)) in _load()


def available():
    _load()
    return bool(_db)
