"""Europarty of a party, looked up in the Europe Elects party database extract (parties.tsv).

lookup(country, *names, year=None) tries each name as an abbreviation or native/English name; alliances
written as "A-B", "A/B", "A+B" are split and the first member with a Europarty wins.
"""
import csv, os, re, unicodedata

EUROPARTIES = {'PES', 'EPP', 'ALDE', 'EDP', 'EGP', 'EFA', 'PEL', 'ELA', 'ECR', 'Patriots.eu', 'ESN', 'Volt', 'PPEU',
               'ECPP', 'ECL', 'ECA', 'APF', 'DiEM25', 'Animal Politics EU'}
ISO = {'EL': 'GR', 'UK': 'GB'}          # Eurostat codes -> the mastersheet's ISO codes
_db = None


def norm(s):
    s = ''.join(c for c in unicodedata.normalize('NFKD', str(s or '')) if not unicodedata.combining(c)).casefold()
    return re.sub(r'[\W_]+', '', s)


def _load():
    global _db
    if _db is None:
        _db = {}
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'parties.tsv')
        for r in csv.DictReader(open(f, encoding='utf-8'), delimiter='\t'):
            ep = r['europarty'].split(';')[0].strip()
            ep = ep if ep in EUROPARTIES else ''
            for k in (r['abbr'], r['native'], r['english']):
                if norm(k):
                    _db.setdefault((r['iso'], norm(k)), []).append((ep, r['ep_start'], r['ep_end']))
    return _db


def _pick(entries, year):
    best = ''
    for ep, s, e in entries:
        ys, ye = re.search(r'(?:19|20)\d\d', s or ''), re.search(r'(?:19|20)\d\d', e or '')
        s = int(ys.group()) if ys else None
        e = int(ye.group()) if ye else None
        if year and ((s and year < s) or (e and year > e)):
            # affiliation not valid that year; an "unaffiliated until X" row means nothing before X
            continue
        if ep:
            return ep
    return best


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
    return None   # unknown to the database (or known and unaffiliated: see known())


def known(country, name):
    return (ISO.get(country, country), norm(name)) in _load()
