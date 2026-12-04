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
  nuts3     optional, municipalities only: the NUTS 3 region it lies in, so results can be added up

Where votes are given, coarser NUTS levels that weren't supplied are added up automatically
(NUTS 3 -> 2 -> 1 -> country, and municipalities -> NUTS 3 when nuts3 is filled in).

Usage: python3 scripts/build_data.py [raw dir] [data dir]
"""
import csv
import glob
import json
import os
import sys
from collections import defaultdict

RAW = sys.argv[1] if len(sys.argv) > 1 else 'raw'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'data'
LEVELS = ['0', '1', '2', '3', 'lau']
NUTS_LEN = {'0': 2, '1': 3, '2': 4, '3': 5}
TYPES = {'ep': 'EP', 'european': 'EP', 'european parliament': 'EP', 'national': 'national', 'parliament': 'national',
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


def read_rows():
    rows = []
    for f in sorted(glob.glob(os.path.join(RAW, '*.csv'))):
        with open(f, encoding='utf-8-sig', newline='') as fh:
            sample = fh.read(4096); fh.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
            for i, r in enumerate(csv.DictReader(fh, dialect=dialect), start=2):
                r = {k.strip().lower(): (v or '').strip() for k, v in r.items() if k}
                if not r.get('election') or not r.get('code') or not r.get('party'):
                    continue
                lvl = r.get('level', '').lower().replace('nuts', '').strip() or '0'
                lvl = 'lau' if lvl in ('lau', 'municipality', 'municipal', 'commune') else lvl
                if lvl not in LEVELS:
                    print(f'{f}:{i}: unknown level "{r.get("level")}" - row skipped'); continue
                rows.append({**r, 'level': lvl, 'code': r['code'].strip(), 'europarty': europarty(r.get('europarty')),
                             'votes': num(r.get('votes')), 'share': num(r.get('share')),
                             'country': (r.get('country') or r['code'][:2]).upper()[:2], '_src': f'{os.path.basename(f)}:{i}'})
    return rows


def build(rows):
    os.makedirs(os.path.join(OUT, 'results'), exist_ok=True)
    by_el = defaultdict(list)
    for r in rows:
        by_el[r['election']].append(r)
    index = []
    for eid, er in sorted(by_el.items()):
        meta = er[0]
        # areas[level][code] = {'n': name, 'c': country, 'parties': {(party, europarty): [votes, share]}}
        areas = {l: {} for l in LEVELS}
        parent3 = {}
        for r in er:
            a = areas[r['level']].setdefault(r['code'], {'n': r.get('name') or r['code'], 'c': r['country'], 'parties': {}})
            key = (r['party'], r['europarty'])
            v = a['parties'].setdefault(key, [0.0, 0.0, False, False])
            if r['votes'] is not None: v[0] += r['votes']; v[2] = True
            if r['share'] is not None: v[1] += r['share']; v[3] = True
            if r['level'] == 'lau' and r.get('nuts3'):
                parent3[r['code']] = r['nuts3'].strip()
        # Add up coarser levels from finer ones where votes are known and the coarser level wasn't supplied.
        supplied = {l: {a['c'] for a in areas[l].values()} for l in LEVELS}

        def roll(src_level, dst_level, parent_of):
            for code, a in areas[src_level].items():
                p = parent_of(code)
                if not p or a['c'] in supplied[dst_level]:
                    continue
                if not all(v[2] for v in a['parties'].values()):
                    continue                    # shares only: can't be added up
                d = areas[dst_level].setdefault(p, {'n': p, 'c': a['c'], 'parties': {}, 'rolled': True})
                for k, v in a['parties'].items():
                    dv = d['parties'].setdefault(k, [0.0, 0.0, True, False]); dv[0] += v[0]
        roll('lau', '3', lambda c: parent3.get(c))
        for src, dst in (('3', '2'), ('2', '1'), ('1', '0')):
            roll(src, dst, lambda c, n=NUTS_LEN[dst]: c[:n] if len(c) > n else None)

        out_levels, countries = {}, set()
        for l in LEVELS:
            if not areas[l]:
                continue
            lv = {}
            for code, a in areas[l].items():
                tot = sum(v[0] for v in a['parties'].values())
                plist = []
                for (party, ep), v in a['parties'].items():
                    share = v[1] if v[3] else (100 * v[0] / tot if tot else None)
                    if share is None:
                        continue
                    plist.append([party, ep, round(share, 2)] + ([int(round(v[0]))] if v[2] else []))
                plist.sort(key=lambda x: -x[2])
                eps = defaultdict(float)
                for p in plist:
                    eps[p[1]] += p[2]
                lv[code] = {'n': a['n'], 'c': a['c'], 'e': {k: round(v, 2) for k, v in sorted(eps.items(), key=lambda x: -x[1])},
                            'p': plist, **({'t': int(round(tot))} if tot else {})}
                countries.add(a['c'])
            out_levels[l] = lv
        with open(os.path.join(OUT, 'results', f'{eid}.json'), 'w', encoding='utf-8') as fh:
            json.dump({'id': eid, 'levels': out_levels}, fh, ensure_ascii=False, separators=(',', ':'))
        typ = TYPES.get((meta.get('type') or '').lower(), meta.get('type') or 'national')
        index.append({'id': eid, 'name': meta.get('election_name') or eid, 'date': meta.get('date', ''), 'type': typ,
                      'countries': sorted(countries), 'levels': [l for l in LEVELS if l in out_levels],
                      'lauCountries': sorted({a['c'] for a in areas['lau'].values()})})
        print(f"{eid}: {', '.join(f'{l}={len(v)}' for l, v in out_levels.items())} areas, countries {', '.join(sorted(countries))}")
    index.sort(key=lambda e: (e['date'], e['name']), reverse=True)
    with open(os.path.join(OUT, 'elections.json'), 'w', encoding='utf-8') as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    rows = read_rows()
    print(f'{len(rows)} result rows read from {RAW}/')
    build(rows)
