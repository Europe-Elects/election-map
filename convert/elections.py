"""Converts the national, regional, local and presidential result files from the "Election Results" folder
into the map's results format (raw/<election>.csv.gz). One function per file; run all with

    python3 convert/elections.py "<Election Results folder>" [raw dir]

Europarties come from the Europe Elects party mastersheet (convert/parties.tsv) for the election year;
parties the mastersheet doesn't know are reported at the end. Municipalities are written with their national
codes where the file has them, otherwise with their names (matched against the map's boundaries at build time).
"""
import csv, gzip, os, re, sys, unicodedata
from collections import defaultdict, Counter

import openpyxl

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))   # shared mastersheet lookup
from europarty import lookup, known

HERE = os.path.dirname(os.path.abspath(__file__))
UNPLACED = []


def norm(s):
    s = ''.join(c for c in unicodedata.normalize('NFKD', str(s or '')) if not unicodedata.combining(c)).casefold()
    return re.sub(r'[\W_]+', '', s)


def lau_names(cc):
    """name -> (code, nuts3) from convert/lau_names/<CC>.csv (Eurostat LAU 2023, via BLUE_EP)."""
    out = {}
    f = os.path.join(HERE, 'lau_names', f'{cc}.csv')
    if os.path.exists(f):
        for r in csv.DictReader(open(f, encoding='utf-8')):
            out.setdefault(norm(r['name']), (r['code'], r['nuts3']))
    return out


_CODES = {}


def lau_nuts3(cc, code):
    """NUTS 3 of a municipality code from convert/lau_names (so results add up even before the map's own
    boundaries are available; the build recomputes it from the boundaries when it has them)."""
    if cc not in _CODES:
        _CODES[cc] = {}
        f = os.path.join(HERE, 'lau_names', f'{cc}.csv')
        if os.path.exists(f):
            for r in csv.DictReader(open(f, encoding='utf-8')):
                _CODES[cc][r['code'].lstrip('0')] = r['nuts3']
    return _CODES[cc].get(str(code).lstrip('0'), '')


def num(x):
    if x is None:
        return 0.0
    if isinstance(x, (int, float)):
        return float(x)
    x = str(x).replace("'", '').replace(' ', '').replace(' ', '').replace('%', '')
    if x.count(',') == 1 and '.' not in x:
        x = x.replace(',', '.')
    try:
        return float(x.replace(',', ''))
    except ValueError:
        return 0.0


def sheet_rows(path, sheet=None):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    for row in ws.iter_rows(values_only=True):
        yield list(row)


class Election:
    """Collects votes per (level, code, name, nuts3, party) and writes them out."""
    def __init__(self, eid, name, date, typ, cc, aliases=None):
        self.eid, self.name, self.date, self.typ, self.cc = eid, name, date, typ, cc
        self.year = int(date[:4])
        self.aliases = aliases or {}
        self.votes = defaultdict(float)
        self.eps = {}

    def add(self, level, code, name, party, votes, nuts3=''):
        if level == 'lau' and code and not nuts3:
            nuts3 = lau_nuts3(self.cc, code)
        if votes:
            self.votes[(level, str(code or ''), name or '', nuts3 or '', party.strip())] += votes

    def europarty(self, party):
        if party not in self.eps:
            names = self.aliases.get(party, []) + [party]
            self.eps[(party, 'names')] = names
            self.eps[party] = lookup(self.cc, *names, year=self.year) or ''
            self.eps[(party, 'known')] = bool(self.eps[party]) or any(known(self.cc, n) for n in names)
        return self.eps[party]

    def write(self, raw):
        os.makedirs(raw, exist_ok=True)
        tot, natl = Counter(), 0.0
        with gzip.open(os.path.join(raw, f'{self.eid}.csv.gz'), 'wt', encoding='utf-8', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['election', 'election_name', 'date', 'type', 'country', 'level', 'code', 'name', 'party', 'europarty', 'votes', 'nuts3', 'lookup'])
            for (level, code, name, nuts3, party), v in sorted(self.votes.items()):
                ep = self.europarty(party)
                w.writerow([self.eid, self.name, self.date, self.typ, self.cc, level, code, name, party, ep,
                            int(v) if float(v).is_integer() else round(v, 2), nuts3, '|'.join(self.eps[(party, 'names')])])
                if level == self.base_level():
                    tot[party] += v; natl += v
        placed = sum(v for p, v in tot.items() if self.eps.get(p))
        print(f'{self.eid}: {len(self.votes)} rows, {natl:,.0f} votes, {100 * placed / natl if natl else 0:.0f}% for parties with a Europarty')
        for p, v in tot.most_common():
            if natl and v / natl >= 0.01 and not self.eps.get(p) and not self.eps.get((p, 'known')):
                UNPLACED.append((self.eid, self.cc, p, round(100 * v / natl, 1)))

    def base_level(self):
        levels = {k[0] for k in self.votes}
        return 'lau' if 'lau' in levels else min(levels)


# ---------------------------------------------------------------------------------------------------------
def norway(src, raw):
    e = Election('no2025', 'Norway · National parliament · 2025', '2025-09-08', 'national', 'NO',
                 {'A': ['Ap', 'Arbeiderpartiet'], 'H': ['H', 'Høyre'], 'FRP': ['FrP', 'Fremskrittspartiet'], 'SP': ['Sp', 'Senterpartiet'],
                  'SV': ['SV'], 'RØDT': ['R', 'Rødt'], 'V': ['V', 'Venstre'], 'KRF': ['KrF', 'Kristelig Folkeparti'], 'MDG': ['MDG']})
    it = sheet_rows(src)
    h = next(it)
    ix = {k: i for i, k in enumerate(h)}
    for r in it:
        if r[ix['Kommunenummer']] is None:
            continue
        code = f"{int(r[ix['Kommunenummer']]):04d}"
        e.add('lau', code, r[ix['Kommunenavn']], str(r[ix['Partikode']]), num(r[ix['Antall stemmer totalt']]))
    e.write(raw)


def romania(src, raw):
    e = Election('ro2024s', 'Romania · National parliament · upper house · 2024', '2024-12-01', 'national', 'RO',
                 {'PARTIDUL SOCIAL DEMOCRAT': ['PSD'], 'PARTIDUL NAȚIONAL LIBERAL': ['PNL'], 'ALIANȚA PENTRU UNIREA ROMÂNILOR': ['AUR'],
                  'UNIUNEA SALVAȚI ROMÂNIA': ['USR'], 'UNIUNEA DEMOCRATĂ MAGHIARĂ DIN ROMÂNIA': ['UDMR / RMDSZ'],
                  'PARTIDUL MIȘCAREA POPULARĂ': ['PMP'], 'FORȚA DREPTEI': ['FD']})
    it = sheet_rows(src)
    h = next(it)
    ix = {k: i for i, k in enumerate(h)}
    pcols = [(i, c[:-len('-voturi')]) for i, c in enumerate(h) if c and str(c).endswith('-voturi')]
    for r in it:
        if r[ix['uat_siruta']] is None:
            continue
        code = str(int(r[ix['uat_siruta']]))
        for i, party in pcols:
            e.add('lau', code, r[ix['uat_name']], party, num(r[i]))
    e.write(raw)


def liechtenstein(src, raw):
    e = Election('li2025', 'Liechtenstein · National parliament · 2025', '2025-02-09', 'national', 'LI')
    rows = list(sheet_rows(src))
    head = rows[0]
    parties = [(i, head[i]) for i in range(len(head)) if head[i] and head[i] not in ('Gebiet', 'Beteiligung')]
    for r in rows[2:]:
        if not r or not r[0] or not str(r[0]).startswith('LI'):
            continue
        for i, p in parties:      # each party has "in %" then "Stimmen"
            e.add('lau', '', r[1], p, num(r[i + 1]), 'LI000')     # codes in the file are not unique: match by name
    e.write(raw)


def burgenland(src, raw):
    e = Election('at-bgld2026', 'Austria (Burgenland) · Regional parliament · 2026', '2026-01-19', 'regional', 'AT')
    it = sheet_rows(src)
    h = next(it)
    pcols = [i for i, c in enumerate(h) if c == 'Party']
    for r in it:
        if not r:
            continue
        gkz = r[0]
        if not isinstance(gkz, (int, float)) or int(gkz) % 100 == 0 or int(gkz) % 100 == 99:
            continue      # state, district, postal-vote rows
        if r[4] and str(r[4]).strip():
            continue      # localities (Ortsteile) inside a municipality: the municipality row already has them
        name = r[3] or r[2]
        for i in pcols:
            if r[i]:
                e.add('lau', str(int(gkz)), name, str(r[i]), num(r[i + 1]))
    e.write(raw)


# French municipal nuances -> names in the mastersheet (lists of the "union"/"divers" kind have no Europarty)
FR_NUANCES = {'LFI': ['LFI'], 'LCOM': ['PCF'], 'LSOC': ['PS'], 'LVEC': ['LÉ'], 'LECO': ['LÉ'], 'LREN': ['RE'], 'LENS': ['RE'],
              'LMDM': ['MoDem'], 'LHOR': ['HOR'], 'LUDI': ['UDI'], 'LLR': ['LR'], 'LRN': ['RN'], 'LREC': ['REC'], 'LUDR': ['UDR'],
              'LDLF': ['DLF'], 'LRDG': ['PRG'], 'LGJ': [], 'LREG': [], 'LEXG': [], 'LEXD': [], 'LDIV': [], 'LDVG': [], 'LDVC': [],
              'LDVD': [], 'LUG': [], 'LUC': [], 'LUD': [], 'LUXD': [], 'LUDV': []}


def france_municipal(src, raw):
    e = Election('fr-mun2026-r1', 'France · Local parliament · 2026 (first round)', '2026-03-15', 'local', 'FR',
                 {k: v for k, v in FR_NUANCES.items()})
    it = sheet_rows(src)
    h = next(it)
    ix = {k: i for i, k in enumerate(h)}
    nuance_cols = [i for i, c in enumerate(h) if c and str(c).startswith('Nuance liste ')]
    for r in it:
        dep, com = r[ix['Code département']], r[ix['Code commune']]
        if com is None:
            continue
        code = str(com).zfill(5) if not isinstance(com, float) else f'{int(com):05d}'
        for i in nuance_cols:
            if i + 3 >= len(r):
                break
            nuance = r[i]
            votes = num(r[i + 3])                    # Nuance, Libellé abrégé, Libellé, Voix
            if not votes:
                continue
            e.add('lau', code, r[ix['Libellé commune']], str(nuance or 'Sans nuance'), votes)
    e.write(raw)


def madeira(src, raw, year, date):
    e = Election(f'pt-ram{year}', f'Portugal (Madeira) · Regional parliament · {year}', date, 'regional', 'PT',
                 {'PPD/PSD': ['PSD'], 'CH': ['CH'], 'JPP': ['JPP'], 'IL': ['IL'], 'PAN': ['PAN'], 'L': ['L'], 'B.E.': ['BE'],
                  'CDS-PP': ['CDS'], 'PCP-PEV': ['PCP', 'PEV'], 'PS': ['PS']})
    rows = list(sheet_rows(src, 'Parish'))
    h = rows[2]
    first = h.index('ADN')
    parties = [(i, h[i]) for i in range(first, len(h), 2) if h[i]]
    for r in rows[3:]:
        if not r or not isinstance(r[0], (int, float)):
            continue
        for i, p in parties:
            e.add('lau', str(int(r[0])), r[1], p, num(r[i]))
    e.write(raw)


def denmark_regions(files, raw):
    e = Election('dk-reg2025', 'Denmark · Regional parliament · 2025', '2025-11-18', 'regional', 'DK')
    names = lau_names('DK')
    for src in files:
        it = sheet_rows(src)
        next(it)
        for r in it:
            if not r or not r[0]:
                continue
            code, nuts3 = names.get(norm(r[0]), ('', ''))
            e.add('lau', code, r[0], f'{r[2]} – {r[3]}' if r[2] else str(r[3]), num(r[5]), nuts3)
    # list letters (A, V, C …) are what the mastersheet uses as abbreviations
    e.aliases = {p: [p.split(' – ')[0]] for (_, _, _, _, p) in e.votes}
    e.write(raw)


def finland_regions(src, raw):
    e = Election('fi-reg2025', 'Finland · Regional parliament · 2025', '2025-04-13', 'regional', 'FI',
                 {'KOK': ['Kok.'], 'VAS': ['Vas.'], 'VIHR': ['Vihr.'], 'RKP': ['SFP'], 'KESK': ['Kesk.', 'KESK']})
    with open(src, encoding='latin1') as f:
        for line in f:
            x = line.split(';')
            if x[3] != 'K':          # municipality totals only (polling-area and county rows would double count)
                continue
            e.add('lau', x[2], x[15].strip() or x[23].strip(), x[11].strip(), int(x[34]))
    e.write(raw)


def hungary_2022(src, raw):
    e = Election('hu2022', 'Hungary · National parliament · 2022 (list vote)', '2022-04-03', 'national', 'HU',
                 {'FIDESZ': ['Fidesz'], 'EM': ['DK', 'MSZP', 'Jobbik', 'MM', 'LMP', 'P'], 'MH': ['MH'], 'MKKP': ['MKKP']})
    names = lau_names('HU')
    with open(src, encoding='utf-8-sig') as f:
        rd = csv.reader(f, delimiter=';')
        h = next(rd)
        ix = {k: i for i, k in enumerate(h)}
        first = ix['valid_votes'] + 1
        for r in rd:
            if r[ix['list_identifier']] not in ('Lista', 'Listás', '') and 'list' not in r[ix['list_identifier']].lower():
                pass
            settlement = r[ix['settlement']]
            key = 'Budapest' if settlement.startswith('Budapest') else settlement
            code, nuts3 = names.get(norm(key), ('', ''))
            for i in range(first, len(h)):
                if r[i]:
                    e.add('lau', code, key, h[i], num(r[i]), nuts3)
    e.write(raw)


def _rlp_nuts3():
    """Kreis (first 5 digits of the AGS) -> NUTS 3, from the LAU list."""
    out = {}
    for r in csv.DictReader(open(os.path.join(HERE, 'lau_names', 'DE.csv'), encoding='utf-8')):
        out.setdefault(r['code'].zfill(8)[:5], r['nuts3'])
    return out


def _rlp_add(e, key_digits, name, votes_by_party, kreis_nuts3):
    """Adds one polling district: its municipality (AGS 07 KKK GGG) comes from the identifier; postal-vote districts
    of a Verbandsgemeinde (municipality 000) count towards the district (Kreis) but aren't drawn."""
    kreis, vg, gem = key_digits[3:6], key_digits[6:8], key_digits[8:11]
    nuts3 = kreis_nuts3.get('07' + kreis, '')
    if gem == '000':
        code, name = f'07{kreis}{vg}-postal', f'Postal votes, VG {vg} ({kreis})'
    else:
        code = f'07{kreis}{gem}'
    for party, v in votes_by_party:
        e.add('lau', code, name, party, v, nuts3 if gem == '000' else '')


def rlp_landtag(src, raw):
    e = Election('de-rp2026', 'Germany (Rhineland-Palatinate) · Regional parliament · 2026', '2026-03-22', 'regional', 'DE',
                 {'GRÜNE': ['GRÜNE'], 'Die Linke': ['LINKE'], 'FREIE WÄHLER': ['FW'], 'Tierschutzpartei': ['Tierschutzp.']})
    kn = _rlp_nuts3()
    rows = sheet_rows(src)
    for _ in range(2):
        next(rows)
    h = next(rows)
    first, last = h.index('gültige Landesstimmen') + 1, h.index('Berechnung Wahlbeteiligung')
    pcols = [(i, h[i]) for i in range(first, last) if h[i] and not str(h[i]).endswith('Prozent')]
    for r in rows:
        if not r or r[2] != 'SB':
            continue                     # polling districts only (municipality and higher rows would double count)
        key = f'{int(r[0]):013d}'
        _rlp_add(e, key, r[3], [(p, num(r[i])) for i, p in pcols if i < len(r)], kn)
    e.write(raw)


def rlp_bundestag(src, raw):
    e = Election('de-bt2025-rp', 'Germany · National parliament · 2025 (Rhineland-Palatinate only, list vote)', '2025-02-23', 'national', 'DE',
                 {'GRÜNE': ['GRÜNE'], 'die Linke': ['LINKE'], 'FREIE WÄHLER': ['FW'], 'Tierschutzpartei': ['Tierschutzp.']})
    kn = _rlp_nuts3()
    it = sheet_rows(src)
    h = next(it)
    seen = set()
    pcols = []
    for i, c in enumerate(h):
        if c and str(c).startswith('Z_') and c not in seen:      # second votes; the second Z_ block is percentages
            seen.add(c); pcols.append((i, c[2:]))
    for r in it:
        if not r or not isinstance(r[0], (int, float)):
            continue
        key = str(int(r[0]))
        _rlp_add(e, key, r[1] or r[2], [(p, num(r[i])) for i, p in pcols if i < len(r)], kn)
    e.write(raw)


ME_ALIASES = {'DPS-SD-DUA-LPCG': ['DPS'], 'DPS': ['DPS'], 'Pokret Evropa sad': ['PES!', 'Pokret Evropa sad'], 'Demokrate-URA': ['DCG', 'URA'],
              'SNP-DEMOS': ['SNP'], 'NOVA-DNP-RP': ['NSD', 'DNP'], 'SDP': ['SDP'], 'BS': ['BS']}


def montenegro_2023(src_parl, src_pres, raw):
    e = Election('me2023', 'Montenegro · National parliament · 2023', '2023-06-11', 'national', 'ME', ME_ALIASES)
    it = sheet_rows(src_parl)
    next(it)
    for r in it:
        if len(r) > 2 and r[0] and r[1]:
            e.add('lau', '', r[1], r[0], num(r[2]), 'ME000')
    e.write(raw)
    for sheet, eid, label, date in (('Presidential_2023_R1', 'me-pres2023-r1', 'Montenegro · President / head of state · 2023 (first round)', '2023-03-19'),
                                    ('Presidential_2023_R2', 'me-pres2023-r2', 'Montenegro · President / head of state · 2023 (second round)', '2023-04-02')):
        e = Election(eid, label, date, 'presidential', 'ME',
                     {'Milo Djukanovic': ['DPS'], 'Jakov Milatovic': ['PES!'], 'Andrija Mandic': ['NSD'], 'Aleksa Becic': ['DCG'],
                      'Draginja Vuksanovic Stankovic': ['SDP']})
        rows = list(sheet_rows(src_pres, sheet))
        h = rows[0]
        cands = [(i, c) for i, c in enumerate(h) if c and c not in ('municipality', 'electorate', 'votes_cast', 'votes_valid', 'source')]
        for r in rows[1:]:
            if r and r[0]:
                for i, c in cands:
                    e.add('lau', '', r[0], c, num(r[i]), 'ME000')
        e.write(raw)


def croatia_local(zip_dir, raw):
    """Croatian local elections 2025, round 1: municipal/city councils (one file per municipality) and county
    assemblies (one file per county, polling stations carry the municipality), both mapped by municipality."""
    names = lau_names('HR')
    multi = defaultdict(list)
    for r in csv.DictReader(open(os.path.join(HERE, 'lau_names', 'HR.csv'), encoding='utf-8')):
        multi[norm(r['name'])].append((r['code'], r['nuts3']))
    council = Election('hr-mun2025', 'Croatia · Local parliament · 2025', '2025-05-18', 'local', 'HR')
    county = Election('hr-cty2025', 'Croatia · Regional parliament · 2025', '2025-05-18', 'regional', 'HR')
    base = os.path.join(zip_dir, 'krug-1')
    for zup in sorted(os.listdir(base)):
        # the county's NUTS 3 code: the one most municipalities in its folder have
        guess = Counter(multi[norm(f.split('_', 2)[2][:-5].replace('_', ' '))][0][1] for f in os.listdir(os.path.join(base, zup))
                        if f.count('_') == 2 and len(multi.get(norm(f.split('_', 2)[2][:-5].replace('_', ' ')), [])) == 1)
        zup_nuts3 = guess.most_common(1)[0][0] if guess else ''
        for f in sorted(os.listdir(os.path.join(base, zup))):
            if not f.endswith('.xlsx'):
                continue
            is_county = f.count('_') == 1          # 557_01.xlsx = county; 557_01_BEDENICA.xlsx = municipality
            e = county if is_county else council
            wb = openpyxl.load_workbook(os.path.join(base, zup, f), read_only=True, data_only=True)
            ws = wb.worksheets[0]                  # assembly / council (the second sheet is the executive)
            h = None
            for r in ws.iter_rows(values_only=True):
                r = list(r)
                if h is None:
                    if r and r[0] == 'Rbr.županije':
                        h = r
                    continue
                if not r or not r[3]:
                    continue
                muni = str(r[3]).strip()
                cands = multi.get(norm(muni), [])
                pick = [c for c in cands if c[1] == zup_nuts3] if len(cands) > 1 else cands
                code, nuts3 = pick[0] if len(pick) == 1 else ('', '')
                for i in range(13, len(h)):
                    if h[i] and i < len(r):
                        party = ' + '.join(x.strip() for x in str(h[i]).split('\n') if x.strip())
                        e.add('lau', code, muni.title(), party, num(r[i]), nuts3)
                        if is_county and zup == 'ZUP_21':      # the City of Zagreb's assembly is also its city council
                            council.add('lau', code, muni.title(), party, num(r[i]), nuts3)
    for e in (council, county):
        # "HRVATSKA DEMOKRATSKA ZAJEDNICA - HDZ + HRVATSKA SOCIJALNO - LIBERALNA STRANKA - HSLS": try each member's
        # abbreviation (after the last " - ") and full name, in list order
        e.aliases = {}
        for (_, _, _, _, p) in e.votes:
            names = []
            for member in p.split(' + '):
                parts = re.split(r'\s+-\s+', member)
                names += [parts[-1], member, parts[0]]
            e.aliases[p] = names
        e.write(raw)


def slovenia_2026(src, raw):
    """Slovenia National Assembly 2026 by electoral district (88 volilni okraji, drawn from geo/district/SI.json)."""
    e = Election('si2026', 'Slovenia · National parliament · 2026', '2026-03-22', 'national', 'SI',
                 {'SDS': ['SDS'], 'SD': ['SD'], 'NSi, SLS, FOKUS': ['NSi', 'SLS'], 'LEVICA IN VESNA': ['L', 'Vesna'],
                  'GIBANJE SVOBODA': ['GS'], 'SVOBODA': ['GS'], 'RESNI.CA': ['Resni.ca'], 'PIRATI': ['PSS']})
    names = {r['code']: r['nuts3'] for r in csv.DictReader(open(os.path.join(HERE, 'lau_names', 'SI.csv'), encoding='utf-8'))}
    rows = list(sheet_rows(src, 'Data'))
    h = rows[4]
    pcols = [(i, str(c).replace('- št. glasov', '').strip()) for i, c in enumerate(h) if c and str(c).endswith('št. glasov')]
    for r in rows[5:]:
        if not r or not r[1] or not str(r[1]).startswith('VO '):
            continue
        m = re.match(r'VO (\d+) - (.*)', str(r[1]))
        code, name = m.group(1), m.group(2).title()
        for i, p in pcols:
            e.add('district', f'SI_VO{code}', name, p, num(r[i]), names.get(code, ''))
    e.write(raw)


ME_PARL_DATES = {'1992': '1992-12-20', '1996': '1996-11-03', '1998': '1998-05-31', '2001': '2001-04-22', '2002': '2002-10-20',
                 '2006': '2006-09-10', '2009': '2009-03-29', '2012': '2012-10-14', '2016': '2016-10-16', '2020': '2020-08-30'}
ME_PRES_DATES = {'1990': ('1990-12-09', '1990-12-23'), '1992-93': ('1992-12-20', '1993-01-10'), '1997': ('1997-10-05', '1997-10-19'),
                 '2003': ('2003-05-11', None), '2008': ('2008-04-06', None), '2013': ('2013-04-07', None), '2018': ('2018-04-15', None)}


def montenegro_history(parl_dir, pres_dir, raw):
    for f in sorted(os.listdir(parl_dir)):
        m = re.match(r'(\d{4})_results per municipality\.xlsx$', f)
        if not m or m.group(1) not in ME_PARL_DATES:
            continue
        y = m.group(1)
        e = Election(f'me{y}', f'Montenegro · National parliament · {y}', ME_PARL_DATES[y], 'national', 'ME', ME_ALIASES)
        it = sheet_rows(os.path.join(parl_dir, f))
        next(it)
        for r in it:
            if len(r) > 2 and r[0] and r[1]:
                e.add('lau', '', r[1], str(r[0]), num(r[2]), 'ME000')
        e.write(raw)
    for f in sorted(os.listdir(pres_dir)):
        m = re.match(r'presidential_([\d-]+)_results per municipality\.xlsx$', f)
        if not m or m.group(1) not in ME_PRES_DATES:
            continue
        y = m.group(1)
        wb = openpyxl.load_workbook(os.path.join(pres_dir, f), read_only=True, data_only=True)
        # one sheet per round ("…_R1", "…_R2"); where two sources exist for a round (1997), the first is used
        sheets = []
        for rnd_tag in ('_R1', '_R2'):
            ws = next((w for w in wb.worksheets if rnd_tag in w.title and 'prison' not in w.title.lower()), None)
            if ws is not None:
                sheets.append(ws)
        for n, ws in enumerate(sheets):
            date = ME_PRES_DATES[y][n] or ME_PRES_DATES[y][0]
            rnd = (' (first round)' if n == 0 else ' (second round)') if len(sheets) > 1 else ''
            e = Election(f'me-pres{y[:4]}' + (f'-r{n + 1}' if rnd else ''), f'Montenegro · President / head of state · {y}{rnd}', date, 'presidential', 'ME')
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            h = rows[0]
            cands = [(i, c) for i, c in enumerate(h) if c and not re.search(r'municip|elector|vote|valid|source|turnout|invalid|cast|regist', str(c), re.I)]
            # candidates -> their party in the mastersheet, so the map can colour them
            for i, c in cands:
                party = ('DPS' if re.search(r'Djukanovic|Vujanovic', str(c)) or (re.search('Bulatovic', str(c)) and y < '1997') else
                         'SDP' if 'Vuksanovic' in str(c) else 'PES!' if 'Milatovic' in str(c) else None)
                if party:
                    e.aliases[str(c)] = [party]
            for r in rows[1:]:
                if r and r[0]:
                    for i, c in cands:
                        if i < len(r):
                            e.add('lau', '', r[0], str(c), num(r[i]), 'ME000')
            e.write(raw)


def vienna(src, raw, eid, label, typ):
    e = Election(eid, label, '2025-04-27', typ, 'AT',
                 {'SPÖ': ['SPÖ'], 'Wiener Volkspartei': ['ÖVP'], 'GRÜNE': ['GRÜNE'], 'Grüne': ['GRÜNE'], 'NEOS': ['NEOS'], 'FPÖ': ['FPÖ'], 'KPÖ': ['KPÖ']})
    it = sheet_rows(src)
    h = next(it)
    first, last = h.index('Invalid votes') + 1, h.index('Status')
    for r in it:
        if r[6] == 'Wien':               # Vienna is a single municipality on the map: use the city-wide total
            for i in range(first, last):
                party = str(h[i])
                short = re.split(r' – | - |\(', party)[0].strip()
                e.aliases[party] = [short, party.split('(')[-1].rstrip(')')] + [x for x in ('SPÖ', 'FPÖ', 'KPÖ', 'NEOS', 'GRÜNE') if x in party.upper()]
                if 'Volkspartei' in party:
                    e.aliases[party].append('ÖVP')
                if 'Sozialdemokratische' in party:
                    e.aliases[party].append('SPÖ')
                e.add('lau', '90001', 'Wien', party, num(r[i]), 'AT130')
            break
    e.write(raw)


def main(base, raw):
    N = os.path.join(base, '02 National parliaments (incl. dependent territory parliaments)')
    R = os.path.join(base, '03 Regional parliaments')
    L = os.path.join(base, '04 Local parliaments')
    P = os.path.join(base, '12 Presidential')
    jobs = [
        lambda: norway(os.path.join(N, 'NO Norway national parliament election 2025.xlsx'), raw),
        lambda: romania(os.path.join(N, 'RO Romania national parliament election 2024.xlsx'), raw),
        lambda: liechtenstein(os.path.join(N, 'FL Liechtenstein national parliament election 2025.xlsx'), raw),
        lambda: burgenland(os.path.join(R, 'AT Burgenland regional parliament election 2026.xlsx'), raw),
        lambda: madeira(os.path.join(R, 'PT Madeira regional parliament election 2024.xlsx'), raw, 2024, '2024-05-26'),
        lambda: madeira(os.path.join(R, 'PT Madeira regional parliament election 2025.xlsx'), raw, 2025, '2025-03-23'),
        lambda: denmark_regions([os.path.join(R, f) for f in sorted(os.listdir(R)) if f.startswith('DK ')], raw),
        lambda: finland_regions(os.path.join(R, 'FI Finland regional parliament elections 2025.csv'), raw),
        lambda: hungary_2022(os.path.join(N, 'HU national parliament 2022 list.csv'), raw),
        lambda: montenegro_2023(os.path.join(N, 'MN Montenegro national parliament elections', '2023_results per municipality.xlsx'),
                                os.path.join(P, 'Montenegro', 'presidential_2023_results per municipality.xlsx'), raw),
        lambda: france_municipal(os.path.join(L, 'FR France local elections (first round) 2026.xlsx'), raw),
        lambda: rlp_landtag(os.path.join(R, 'DE Rhineland-Palatinate regional parliament election 2026.xlsx'), raw),
        lambda: rlp_bundestag(os.path.join(N, 'DE Germany (Rhineland-Palatinate) national parliament election 2026.xlsx'), raw),
        lambda: croatia_local(os.environ.get('HR_DIR', 'hr'), raw),
        lambda: slovenia_2026(os.path.join(N, 'SI Slovenia national parliament election 2026.xlsx'), raw),
        lambda: montenegro_history(os.path.join(N, 'MN Montenegro national parliament elections'), os.path.join(P, 'Montenegro'), raw),
        lambda: vienna(os.path.join(R, 'AT Vienna regional parliament election 2025.xlsx'), raw, 'at-w2025', 'Austria (Vienna) · Regional parliament · 2025', 'regional'),
        lambda: vienna(os.path.join(L, 'AT Vienna local parliament elections 2025.xlsx'), raw, 'at-w2025-bv', 'Austria (Vienna) · Local parliament · 2025', 'local'),
    ]
    only = set(sys.argv[3:])
    for i, job in enumerate(jobs):
        if only and str(i) not in only:
            continue
        job()
    print('\nParties with 1%+ that the mastersheet does not know:')
    for u in UNPLACED:
        print('  ', u)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'raw')
