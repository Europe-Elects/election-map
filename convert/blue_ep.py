"""BLUE_EP (Hublet 2024, CC BY 4.0, doi:10.5281/zenodo.14569325) -> raw/ep<year>/<CC>.csv.gz

Municipality-level EP 2019 and 2024 results for the EU27. Europarties come from the Europe Elects party
mastersheet (convert/parties.tsv) for the election year. BLUE_EP's own party abbreviations are linked to
the mastersheet with ALIASES below; parties that still can't be placed are listed at the end.

Usage: python3 convert/blue_ep.py <BLUE_EP folder> [raw dir]
"""
import csv, gzip, os, sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))   # shared mastersheet lookup
from europarty import lookup, known

# (country, BLUE abbreviation) -> names to look up in the mastersheet (abbreviation or native name)
ALIASES = {
    ('BE', 'SP.A'): ['Vooruit'], ('BE', 'PTB/PVDA'): ['PTB-PVDA'],
    ('BG', 'ГЕРБ'): ['GERB'], ('BG', 'ГЕРБ-СДС'): ['GERB'], ('BG', 'БСП'): ['BSP'], ('BG', 'ДПС'): ['DPS'],
    ('BG', 'ПП-ДБ'): ['PP', 'DSB'], ('BG', 'Бъзраждане'): ['V'], ('BG', 'Възраждане'): ['V'], ('BG', 'ВМРО'): ['VMRO'],
    ('BG', 'ИТН'): ['ITN'], ('BG', 'ДБ-ДСБ'): ['DSB'], ('BG', 'Воля'): ['VOLYA'],
    ('CY', 'ΔΗΣΥ'): ['DISY'], ('CY', 'ΑΚΕΛ'): ['AKEL'], ('CY', 'ΕΛΑΜ'): ['ELAM'], ('CY', 'ΕΔΕΚ'): ['EDEK'],
    ('CY', 'ΔΗΠΑ'): ['DIPA'], ('CY', 'ΚΟΠ'): ['KOSP'], ('CY', 'ΚΟΣΠ'): ['KOSP'], ('CY', 'Βολτ'): ['Volt'],
    ('CZ', 'PaM'): ['Přísaha', 'AUTO'],
    ('DE', 'Tierschutzpartei'): ['Tierschutzp.'],
    ('EE', 'Ref'): ['RE'], ('EE', 'I'): ['Isamaa'], ('EE', 'Kesk'): ['KE'],
    ('EL', 'ΝΔ'): ['ND'], ('EL', 'ΣΥΡΙΖΑ'): ['SYRIZA'], ('EL', 'ΠΑΣΟΚ-ΚΙΝΑΛ'): ['PASOK - KINAL', 'PASOK'],
    ('EL', 'ΚΙΝΑΛ'): ['PASOK'], ('EL', 'ΚΚΕ'): ['KKE'], ('EL', 'ΦΛ'): ['FL'], ('EL', 'ΝΑ'): ['NA'],
    ('EL', 'ΜέΡΑ25'): ['MeRA25'],
    ('ES', 'AR'): ['ERC', 'EH Bildu', 'BNG'], ('ES', 'CEUS'): ['EAJ/PNV'], ('ES', 'Junts UE'): ['Junts'],
    ('FR', 'FN'): ['RN'], ('FR', 'EÉLV-AÉI-RPS'): ['LÉ'],
    ('HU', 'MHM'): ['MH'],
    ('IT', 'AVS'): ['EV', 'SI'], ('IT', 'SUE'): ['+E'], ('IT', 'LS'): ['PRC'],
    ('LT', 'LRLS'): ['LS'], ('LT', 'LLRA'): ['LLRA-KŠS'],
    ('LV', 'JV'): ['V'],
    ('PL', 'KE'): ['PO'], ('PL', 'KO'): ['KO', 'PO'], ('PL', 'LR'): ['NL'],
    ('PT', 'PPD/PSD.CDS-PP.PPM'): ['PSD'],
    ('RO', 'UDMR'): ['UDMR / RMDSZ'],
}
SOURCE = 'BLUE_EP (F. Hublet, Groupe d’études géopolitiques, 2024, CC BY 4.0)'
SKIP_COLS = {'lau_code', 'lau_name', 'nuts3_region', 'registered', 'turnout', 'invalid_votes', 'blank_votes'}


def main(src, raw):
    unplaced = []
    for year in ('2024', '2019'):
        parties = {(p['member_state'], p['party_abbreviation']): p
                   for p in csv.DictReader(open(os.path.join(src, year, 'parties.csv'), encoding='utf-8'))}
        special = {r['lau_code']: r['comment'] for r in csv.DictReader(open(os.path.join(src, year, 'special_spatial_units.csv'), encoding='utf-8'))}
        out_dir = os.path.join(raw, f'ep{year}'); os.makedirs(out_dir, exist_ok=True)
        ep_cache, totals, national = {}, Counter(), Counter()
        for f in sorted(os.listdir(os.path.join(src, year))):
            cc = f[:-4]
            if len(cc) != 2 or cc == 'EU':
                continue
            rd = csv.reader(open(os.path.join(src, year, f), encoding='utf-8'))
            h = next(rd)
            pcols = [(i, c) for i, c in enumerate(h) if c not in SKIP_COLS]
            for i, c in pcols:
                if (cc, c) not in ep_cache:
                    p = parties.get((cc, c), {})
                    names = ALIASES.get((cc, c), []) + [c] + [n for n in p.get('national_party_names', '').split(';') if n.strip()]
                    ep_cache[(cc, c)] = lookup(cc, *names, year=int(year)) or ''
                    ep_cache[(cc, c, 'names')] = '|'.join(n.strip() for n in names if n.strip())
                    ep_cache[(cc, c, 'known')] = bool(ep_cache[(cc, c)]) or any(known(cc, n) for n in names)
            with gzip.open(os.path.join(out_dir, f'{cc}.csv.gz'), 'wt', encoding='utf-8', newline='') as fh:
                w = csv.writer(fh)
                w.writerow(['election', 'election_name', 'date', 'type', 'country', 'level', 'code', 'name', 'party', 'europarty', 'votes', 'nuts3', 'source', 'lookup'])
                meta = [f'ep{year}', f'European Parliament · {year}', '2024-06-09' if year == '2024' else '2019-05-26', 'EP', cc, 'lau']
                for row in rd:
                    code, name, nuts3 = row[0], row[1], row[2]
                    for i, c in pcols:
                        try:
                            v = float(row[i] or 0)
                        except ValueError:
                            continue
                        if v <= 0:
                            continue
                        totals[(cc, c)] += v; national[cc] += v
                        w.writerow(meta + [code, name, c, ep_cache[(cc, c)], int(v) if v.is_integer() else v, nuts3, SOURCE, ep_cache[(cc, c, 'names')]])
            print(f'ep{year} {cc}: written')
        for (cc, c), v in totals.items():
            if not ep_cache[(cc, c)] and not ep_cache[(cc, c, 'known')] and v / national[cc] >= 0.01:
                unplaced.append((year, cc, c, round(100 * v / national[cc], 1), parties.get((cc, c), {}).get('national_party_names', '')[:60]))
        share = sum(v for k, v in totals.items() if ep_cache[k]) / sum(national.values())
        print(f'ep{year}: {100 * share:.1f}% of votes for parties with a Europarty')
    print('\nParties with 1%+ not in the mastersheet:')
    for u in sorted(unplaced):
        print('  ', u)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'raw')
