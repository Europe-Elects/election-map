"""Turns the results files in raw/*.csv into what the map reads:

  data/elections.json         list of elections (id, name, date, type, countries, levels with data)
  data/results/<election>.json  per level, per area: name, Europarty shares, party results

Results format (one row per party per area; see README.md):
  election, election_name, date, type, country, level, code, name, party, europarty, votes, share, nuts3

  type      EP | national | regional | local
  level     0 (country), 1, 2, 3 (NUTS), lau (municipality)
  code      NUTS code (DE, DE2, DE21, DE212) or, for municipalities, the GISCO LAU id (DE_09162000)
  europarty PES, EPP, ALDE, EDP, EGP, EFA, PEL, ELA, ECR, Patriots.eu, ESN, Volt, PPEU, ECPP, ECL,
            Animal Politics EU - or empty for parties without one
  votes / share  at least one of them; share in % (if only votes are given, shares are worked out)
  nuts3     optional, municipalities only: the NUTS 3 region it lies in (otherwise worked out from the map)

Municipalities: the code can be the national code (INSEE, AGS, SIRUTA, kommunenummer …) or Eurostat's LAU
id; if it can't be matched, the name is tried. Unmatched municipalities are listed in the build log.

Where votes are given, coarser NUTS levels that weren't supplied are added up automatically
(NUTS 3 -> 2 -> 1 -> country, and municipalities -> NUTS 3 when nuts3 is filled in).

Files may sit in sub-folders of raw/ and may be gzipped (.csv.gz). Municipal results are written per
country (data/results/<election>/lau/<CC>.json) so the map only loads the countries it shows.

Usage: python3 scripts/build_data.py [raw dir] [data dir]
"""
import csv
import glob
import gzip
import io
import json
import os
import sys
from collections import defaultdict, Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geo_match import Geo
import europarty as EPDB


class Europarties:
    """Re-reads every party's Europarty from the mastersheet at build time, so the map follows the sheet:
    by Europe Elects Entity ID where party_ids.csv links the party to one, otherwise by the names in the row's
    `lookup` column (or the party name). Parties the sheet doesn't know keep the Europarty written in raw/."""
    def __init__(self, ids_file='party_ids.csv'):
        self.ok = EPDB.available()
        self.ids = {}
        if os.path.exists(ids_file):
            for r in csv.DictReader(open(ids_file, encoding='utf-8-sig')):
                if r.get('entity_id'):
                    self.ids[(r['country'].strip().upper(), r['party'].strip())] = r['entity_id'].strip()
        self.memo, self.changed, self.ideo_memo = {}, Counter(), {}
        print(f"Europarties from {EPDB.SOURCE or 'raw/ only (no mastersheet found)'}; {len(self.ids)} parties linked by entity ID")

    def __call__(self, r):
        if not self.ok:
            return r['europarty']
        year = int((r.get('date') or '0')[:4] or 0) or None
        key = (r['country'], r['party'], r.get('lookup', ''), year, r['europarty'])
        if key not in self.memo:
            eid = self.entity(r)
            if eid:
                ep = EPDB.by_id(eid, year)
                ep = r['europarty'] if ep is None else ep
            else:
                names = self.names(r)
                ep = EPDB.lookup(r['country'], *names, year=year)
                if ep is None:
                    ep = '' if any(EPDB.known(r['country'], n, *names, year=year) for n in names) else r['europarty']
            ep = europarty(ep)
            if ep != r['europarty']:
                self.changed[(r['country'], r['party'], r['europarty'] or '–', ep or '–')] += 1
            self.memo[key] = ep
        return self.memo[key]

    def entity(self, r):
        """Europe Elects Entity ID: from party_ids.csv, or an "id:<ID>" entry in the row's lookup column."""
        eid = self.ids.get((r['country'], r['party']))
        if not eid:
            eid = next((n[3:] for n in (r.get('lookup') or '').split('|') if n.startswith('id:')), None)
        return eid

    @staticmethod
    def names(r):
        if 'lookup' not in r:
            return [r['party']]
        return [n for n in (r.get('lookup') or '').split('|') if n and not n.startswith('id:')]

    def ideology(self, r):
        """Main ideological orientation from the mastersheet (by entity ID, else by name)."""
        year = int((r.get('date') or '0')[:4] or 0) or None
        key = (r['country'], r['party'], r.get('lookup', ''), year if year and year < 1990 else None, r.get('ideology_fallback', ''))
        if key not in self.ideo_memo:
            eid = self.entity(r)
            names = self.names(r)
            self.ideo_memo[key] = ((EPDB.ideology_by_id(eid) if eid else '') or EPDB.ideology(r['country'], *names, year=year)
                                   or r.get('ideology_fallback', ''))   # e.g. from the ParlGov party family
        return self.ideo_memo[key]

    def report(self):
        for (cc, p, old, new), n in sorted(self.changed.items()):
            print(f'  Europarty from the mastersheet: {cc} {p}: {old} -> {new}')

RAW = sys.argv[1] if len(sys.argv) > 1 else 'raw'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'data'
LEVELS = ['0', '1', '2', '3', 'district', 'lau']
SUB = ('district', 'lau')          # levels drawn from per-country boundary files, stored per country
NUTS_LEN = {'0': 2, '1': 3, '2': 4, '3': 5}
TYPES = {'presidential': 'presidential', 'president': 'presidential', 'ep': 'EP', 'european': 'EP', 'european parliament': 'EP', 'national': 'national', 'parliament': 'national',
         'regional': 'regional', 'local': 'local', 'municipal': 'local'}
ALIASES = {'s&d': 'PES', 'socialists': 'PES', 'renew': 'ALDE', 're': 'ALDE', 'greens': 'EGP', 'green': 'EGP',
           'patriots': 'Patriots.eu', 'pfe': 'Patriots.eu', 'left': 'PEL', 'european left': 'PEL', 'epp': 'EPP',
           'pes': 'PES', 'alde': 'ALDE', 'edp': 'EDP', 'egp': 'EGP', 'efa': 'EFA', 'pel': 'PEL', 'ela': 'ELA',
           'ecr': 'ECR', 'patriots.eu': 'Patriots.eu', 'esn': 'ESN', 'volt': 'Volt', 'ppeu': 'PPEU', 'ecpp': 'ECPP',
           'ecpm': 'ECPP', 'ecl': 'ECL', 'animal politics eu': 'Animal Politics EU', 'none': '', 'ni': '', '-': ''}


def num(x):
    x = str(x or '').strip().replace('%', '').replace(' ', '').replace(' ', '')
    if not x:
        return None
    if x.count(',') == 1 and x.count('.') == 0:
        x = x.replace(',', '.')          # 12,5 -> 12.5
    x = x.replace(',', '')               # 1,234,567 -> 1234567
    try:
        return float(x)
    except ValueError:
        return None


def europarty(x):
    x = (x or '').strip()
    return ALIASES.get(x.lower(), x)


def iter_rows():
    files = sorted(glob.glob(os.path.join(RAW, '**', '*.csv'), recursive=True) +
                   glob.glob(os.path.join(RAW, '**', '*.csv.gz'), recursive=True))
    for f in files:
        if not os.path.isfile(f):
            continue                     # e.g. a folder that happens to be named *.csv
        opener = gzip.open if f.endswith('.gz') else open
        with opener(f, 'rt', encoding='utf-8-sig', newline='') as fh:
            sample = fh.read(4096); fh.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
            except csv.Error:
                dialect = csv.excel
            for i, r in enumerate(csv.DictReader(fh, dialect=dialect), start=2):
                r = {k.strip().lower(): (v or '').strip() for k, v in r.items() if k}
                if not r.get('election') or not (r.get('code') or r.get('name')) or not r.get('party'):
                    continue
                lvl = r.get('level', '').lower().replace('nuts', '').strip() or '0'
                lvl = 'lau' if lvl in ('lau', 'municipality', 'municipal', 'commune') else lvl
                lvl = 'district' if lvl in ('district', 'constituency', 'electoral district') else lvl
                if lvl not in LEVELS:
                    print(f'{f}:{i}: unknown level "{r.get("level")}" - row skipped'); continue
                yield {**r, 'level': lvl, 'code': (r.get('code') or '').strip(), 'europarty': europarty(r.get('europarty')),
                       'votes': num(r.get('votes')), 'share': num(r.get('share')),
                       'country': (r.get('country') or r.get('code', '')[:2]).upper()[:2]}


class Resolver:
    """National municipality codes / names -> Eurostat LAU ids, plus NUTS 3 where missing.
    Municipal units that aren't on the map (postal votes, voters abroad, special districts) are kept for adding
    up into NUTS 3 and above when their NUTS 3 code is known, but not drawn."""
    def __init__(self, geo):
        self.geo, self.memo, self.unmatched = geo, {}, defaultdict(set)

    def __call__(self, r):
        if r['level'] != 'lau':
            return r
        cc = r['country']
        key = (cc, r['code'], r.get('name'), r.get('nuts3'))
        if key not in self.memo:
            if not self.geo.has_lau(cc):
                code = r['code'] if not r['code'] or r['code'].upper().startswith(cc + '_') else f"{cc}_{r['code']}"
                # no municipal boundaries for this country: still add the results up when the NUTS 3 code is known
                self.memo[key] = (code, True) if code else ((f"{cc}_{r.get('name')}" if r.get('nuts3') else None), False)
            else:
                lau_id = self.geo.find(cc, r['code'], r.get('name'), r.get('nuts3'))
                self.memo[key] = (lau_id, True) if lau_id else ((r['code'] or None), False)
        lau_id, drawn = self.memo[key]
        if not lau_id:
            self.unmatched[(r['election'], cc)].add(r.get('name') or '?'); return None
        if not drawn:
            if not r.get('nuts3'):
                self.unmatched[(r['election'], cc)].add(f"{r['code']} {r.get('name') or ''}".strip()); return None
            r['nogeo'] = True
        r['code'] = lau_id
        if drawn and self.geo.has_lau(cc):
            # place the municipality in a NUTS 3 region of the map's own (2024) edition, when its outline is known
            r['nuts3'] = self.geo.nuts3_of(cc, lau_id) or r.get('nuts3') or ''
        if not r.get('name'):
            r['name'] = self.geo.name(cc, lau_id) or lau_id
        return r

    def report(self):
        for (eid, cc), names in sorted(self.unmatched.items()):
            sample = ', '.join(sorted(n for n in names if n)[:12])
            print(f'  {eid}: {len(names)} {cc} municipal units not found on the map and left out: {sample}{" …" if len(names) > 12 else ""}')


def area_json(a, decimals=2, top=None):
    tot = sum(v[0] for v in a['parties'].values())
    plist = []
    for (party, ep, ideo), v in a['parties'].items():
        share = v[1] if v[3] else (100 * v[0] / tot if tot else None)
        if share is None or (v[2] and v[0] == 0 and not v[3]):
            continue
        plist.append([party, ep, round(share, decimals), int(round(v[0])) if v[2] else None, ideo])
    plist.sort(key=lambda x: -x[2])
    eps, ideos = defaultdict(float), defaultdict(float)
    for p in plist:
        eps[p[1]] += p[2]
        ideos[p[4]] += p[2]
    if top and len(plist) > top:      # municipalities: Europarty totals stay complete, the party list keeps the largest
        plist = plist[:top]
    return {'n': a['n'], 'c': a['c'], 'e': {k: round(v, decimals) for k, v in sorted(eps.items(), key=lambda x: -x[1])},
            'i': {k: round(v, decimals) for k, v in sorted(ideos.items(), key=lambda x: -x[1])},
            'p': plist, **({'t': int(round(tot))} if tot else {})}


def build():
    os.makedirs(os.path.join(OUT, 'results'), exist_ok=True)
    resolve = Resolver(Geo(os.environ.get('GEO_DIR', 'geo')))
    eps = Europarties()
    els = {}          # election id -> {'meta', 'areas': {level: {code: area}}, 'parent3', 'nogeo'}
    n = 0
    for r in iter_rows():
        r = resolve(r)
        if r is None:
            continue
        r['europarty'] = eps(r)
        r['ideology'] = eps.ideology(r)
        n += 1
        e = els.setdefault(r['election'], {'meta': r, 'areas': {l: {} for l in LEVELS}, 'parent3': {}, 'nogeo': set()})
        a = e['areas'][r['level']].setdefault(r['code'], {'n': r.get('name') or r['code'], 'c': r['country'], 'parties': {}})
        v = a['parties'].setdefault((r['party'], r['europarty'], r['ideology']), [0.0, 0.0, False, False])
        if r['votes'] is not None: v[0] += r['votes']; v[2] = True
        if r['share'] is not None: v[1] += r['share']; v[3] = True
        if r['level'] in SUB:
            if r.get('nuts3'): e['parent3'][(r['level'], r['code'])] = r['nuts3'].strip()
            if r.get('nogeo'): e['nogeo'].add(r['code'])
    print(f'{n} result rows read from {RAW}/')
    resolve.report()
    eps.report()

    index = []
    for eid, e in sorted(els.items()):
        meta, areas, parent3 = e['meta'], e['areas'], e['parent3']
        supplied = {l: set(areas[l]) for l in LEVELS}      # area codes given directly in raw/

        def roll(src_level, dst_level, parent_of, done):
            for code, a in areas[src_level].items():
                if a['c'] in done:
                    continue
                p = parent_of(code)
                if not p or p in supplied[dst_level] or not all(v[2] for v in a['parties'].values()):
                    continue                    # no parent, parent given directly, or shares only (can't be added up)
                d = areas[dst_level].setdefault(p, {'n': p, 'c': a['c'], 'parties': {}})
                for k, v in a['parties'].items():
                    dv = d['parties'].setdefault(k, [0.0, 0.0, True, False]); dv[0] += v[0]
        # NUTS 3 from municipalities, or else from electoral districts (never both for one country)
        done3 = set()
        for sub in ('lau', 'district'):
            roll(sub, '3', lambda c, sub=sub: parent3.get((sub, c)), done3)
            done3 |= {a['c'] for code, a in areas['3'].items() if code not in supplied['3']}
        # Each coarser level is added up from the finest results available for each area, so a country reported
        # partly by NUTS 3 and partly by NUTS 2 (Attica in Greece, the islands in Spain) is counted in full.
        # Codes shorter than NUTS 3 (e.g. "MT" for a country-wide constituency) still count at country level.
        for dst in ('2', '1', '0'):
            n = NUTS_LEN[dst]
            for src in [l for l in ('3', '2', '1') if NUTS_LEN[l] > n]:
                ls = NUTS_LEN[src]
                finer = {c[:ls] for f in ('3', '2', '1') if NUTS_LEN[f] > ls for c in areas[f]}
                roll(src, dst, lambda c, n=n, finer=finer: None if c in finer else
                     (c[:n] if (len(c) > n or (n == 2 and len(c) >= 2)) else None), set())

        out_levels, countries = {}, set()
        for l in ('0', '1', '2', '3'):
            if areas[l]:
                out_levels[l] = {code: area_json(a) for code, a in areas[l].items()}
                countries |= {a['c'] for a in areas[l].values()}
        sub_cc = {}
        for sub in SUB:
            by_cc = defaultdict(dict)
            for code, a in areas[sub].items():
                if sub != 'lau' or code not in e['nogeo']:
                    by_cc[a['c']][code] = area_json(a, 1, top=10 if sub == 'lau' else None)
            if by_cc:
                d = os.path.join(OUT, 'results', eid, sub); os.makedirs(d, exist_ok=True)
                for cc, lv in by_cc.items():
                    with open(os.path.join(d, f'{cc}.json'), 'w', encoding='utf-8') as fh:
                        json.dump(lv, fh, ensure_ascii=False, separators=(',', ':'))
                countries |= set(by_cc)
            sub_cc[sub] = sorted(by_cc)
        lau_cc = sub_cc['lau']
        with open(os.path.join(OUT, 'results', f'{eid}.json'), 'w', encoding='utf-8') as fh:
            json.dump({'id': eid, 'levels': out_levels}, fh, ensure_ascii=False, separators=(',', ':'))
        typ = TYPES.get((meta.get('type') or '').lower(), meta.get('type') or 'national')
        levels = [l for l in ('0', '1', '2', '3') if l in out_levels] + [l for l in SUB if sub_cc[l]]
        index.append({'id': eid, 'name': meta.get('election_name') or eid, 'date': meta.get('date', ''), 'type': typ,
                      'source': meta.get('source', ''),
                      'countries': sorted(countries), 'levels': levels, 'lauCountries': lau_cc, 'districtCountries': sub_cc['district']})
        counts = ', '.join(f'{l}={len(v)}' for l, v in out_levels.items()) + ''.join(
            f", {l}={len(areas[l])}" for l in SUB if sub_cc[l])
        print(f"{eid}: {counts} areas, countries {', '.join(sorted(countries))}")
    index.sort(key=lambda e: (e['date'], e['name']), reverse=True)
    with open(os.path.join(OUT, 'elections.json'), 'w', encoding='utf-8') as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    build()
