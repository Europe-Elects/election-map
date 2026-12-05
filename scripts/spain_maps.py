"""Spain: the Europe Elects Spain maps file -> raw/spain/<election>.csv.gz

Reads the maps file the Spain election pages use (the live 2026 file, or the 2023 file built from the ministry's
final result): Congress vote shares for the country, the 19 regions, the 52 provinces and the 8,131 municipalities.

  regions        -> NUTS 2       provinces -> NUTS 3 (the Balearic and Canary provinces are not NUTS 3 regions)
  municipalities -> municipal level (INE codes = Eurostat LAU codes)

Party keys are the ministry's abbreviations; names and Europe Elects Entity IDs follow the Spain pages
(assets/es-parties.js). Entity IDs go into the `lookup` column as "id:<ID>" so the build takes the Europarty
and ideology straight from the mastersheet.

Usage: python3 scripts/spain_maps.py <maps file .json> <out dir> [--municipal-only]
  --municipal-only  only the municipalities, for an election whose other levels come from another source
"""
import csv, gzip, json, os, re, sys

# the ministry's abbreviation -> (Europe Elects label, Entity ID), as in the Spain pages' assets/es-parties.js
PARTIES = {
    'PP': ('PP', 'ES570927'), 'PSOE': ('PSOE', 'ES477727'), 'VOX': ('Vox', 'ES867108'), 'SUMAR': ('Sumar', 'ALA110'),
    'ERC': ('ERC', 'ES678120'), 'JxCAT - JUNTS': ('Junts', 'ES731801'), 'JxCat': ('Junts', 'ES731801'),
    'EH Bildu': ('EH Bildu', 'ES120670'), 'EH BILDU': ('EH Bildu', 'ES120670'), 'EAJ-PNV': ('EAJ PNV', 'ES103956'),
    'B.N.G.': ('BNG', 'ES014003'), 'BNG': ('BNG', 'ES014003'), 'CCa': ('CC', 'ES319562'), 'CCa-1ºCAN': ('CC', 'ALA118'),
    'U.P.N.': ('UPN', 'ES096274'), 'UPN-PP': ('UPN–PP', 'ALA291'), 'FA': ('FA', 'ALA277'),
    'PODEMOS': ('Podemos', 'ES976941'), 'NC-BC, PODEMOS, IU, SUMAR': ('UPC', 'ALA279'),
    'COMPROMIS-EUPV-PODEM-ERPV': ('Compromís', 'ALA278'), 'TERUEL EXISTE': ('Teruel Existe', 'ALA280'),
    'D21': ('D21+', 'ALA281'), 'SALF': ('SALF', 'ES899539'), 'ADELANTE ANDALUCÍA': ('Adelante Andalucía', 'ES474545'),
    'PACMA': ('PACMA', 'ES999981'), 'GBAI': ('Geroa Bai', 'ALA468'), 'ERC-EH BILDU': ('ERC–EH Bildu', 'ALA283'),
    'IZQUIERDAS POR LA INDEPENDENCIA': ('ERC–EH Bildu', 'ALA457'), 'C-DEM': ('Comuns', 'ALA284'),
    'ASG': ('ASG', 'ES661305'), 'A.H.I.': ('AHI', 'ES040051'), 'OTHERS': ('Others', None),
}
NOT_PARTY = {'name', 'turnout', 't14', 't18', 't20', 'counted_pct', 'prev', 'prev_t14', 'prev_t18', 'prev_t20'}
# province names -> NUTS 3 (2024); the Balearic and Canary provinces are left out (their NUTS 3 regions are islands)
PROVINCE_ALIAS = {
    'araba': 'ES211', 'alava': 'ES211', 'gipuzkoa': 'ES212', 'guipuzcoa': 'ES212', 'bizkaia': 'ES213', 'vizcaya': 'ES213',
    'a coruna': 'ES111', 'coruna': 'ES111', 'lugo': 'ES112', 'ourense': 'ES113', 'orense': 'ES113', 'pontevedra': 'ES114',
    'asturias': 'ES120', 'cantabria': 'ES130', 'navarra': 'ES220', 'la rioja': 'ES230', 'huesca': 'ES241',
    'teruel': 'ES242', 'zaragoza': 'ES243', 'madrid': 'ES300', 'avila': 'ES411', 'burgos': 'ES412', 'leon': 'ES413',
    'palencia': 'ES414', 'salamanca': 'ES415', 'segovia': 'ES416', 'soria': 'ES417', 'valladolid': 'ES418',
    'zamora': 'ES419', 'albacete': 'ES421', 'ciudad real': 'ES422', 'cuenca': 'ES423', 'guadalajara': 'ES424',
    'toledo': 'ES425', 'badajoz': 'ES431', 'caceres': 'ES432', 'barcelona': 'ES511', 'girona': 'ES512',
    'gerona': 'ES512', 'lleida': 'ES513', 'lerida': 'ES513', 'tarragona': 'ES514', 'alicante': 'ES521',
    'alacant': 'ES521', 'castellon': 'ES522', 'castello': 'ES522', 'valencia': 'ES523', 'almeria': 'ES611',
    'cadiz': 'ES612', 'cordoba': 'ES613', 'granada': 'ES614', 'huelva': 'ES615', 'jaen': 'ES616', 'malaga': 'ES617',
    'sevilla': 'ES618', 'murcia': 'ES620', 'ceuta': 'ES630', 'melilla': 'ES640'}
REGION_ALIAS = {
    'galicia': 'ES11', 'asturias': 'ES12', 'cantabria': 'ES13', 'pais vasco': 'ES21', 'euskadi': 'ES21', 'navarra': 'ES22',
    'rioja': 'ES23', 'aragon': 'ES24', 'madrid': 'ES30', 'castilla y leon': 'ES41', 'castilla la mancha': 'ES42',
    'extremadura': 'ES43', 'cataluna': 'ES51', 'catalunya': 'ES51', 'valenciana': 'ES52', 'balears': 'ES53',
    'baleares': 'ES53', 'andalucia': 'ES61', 'murcia': 'ES62', 'ceuta': 'ES63', 'melilla': 'ES64', 'canarias': 'ES70'}
MONTHS = {m: i + 1 for i, m in enumerate(['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
                                           'september', 'october', 'november', 'december'])}
SOURCE = 'Ministerio del Interior (infoelectoral), via the Europe Elects Spain maps'


def nm(s):
    import unicodedata
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'[^a-z0-9]+', ' ', s).strip()
    return re.sub(r'^(comunidad|comunitat|region de|principado de|comunidad foral de|illes|ciudad autonoma de|ciudad de)\s+', '', s)


def lookup_code(name, table):
    n = nm(name)
    for k, v in table.items():
        if n == k or n.startswith(k + ' ') or n.endswith(' ' + k) or k in n.split('/'):
            return v
    for k, v in table.items():
        if k in n:
            return v
    return None


def election_date(label):
    m = re.search(r'(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})', label or '')
    if m and m.group(2).lower() in MONTHS:
        return f'{m.group(3)}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}'
    return None


def main(src, out, municipal_only=False):
    d = json.load(open(src, encoding='utf-8'))
    date = election_date(d.get('election', '')) or '2026-11-29'
    eid = f'es-nat-{date}'
    name = f'Spain · National parliament · {date[:4]}'
    os.makedirs(out, exist_ok=True)
    rows, skipped = [], []

    def add(level, code, area_name, area):
        for k, v in area.items():
            if k in NOT_PARTY or not isinstance(v, (int, float)) or v <= 0:
                continue
            label, ent = PARTIES.get(k, (k, None))
            look = '|'.join(x for x in (f'id:{ent}' if ent else '', label, k) if x) if k != 'OTHERS' else 'Others'
            rows.append([eid, name, date, 'national', 'ES', level, code, area_name, label, '', '', v, SOURCE, look])

    if not municipal_only:
        add('0', 'ES', 'España', d.get('national', {}))
        for code, a in (d.get('regions') or {}).items():
            c = lookup_code(a.get('name'), REGION_ALIAS)
            add('2', c, a.get('name'), a) if c else skipped.append(a.get('name'))
        for code, a in (d.get('provinces') or {}).items():
            c = lookup_code(a.get('name'), PROVINCE_ALIAS)
            if c:
                add('3', c, a.get('name'), a)
    for code, a in (d.get('municipalities') or {}).items():
        add('lau', code, a.get('name'), a)
    f = os.path.join(out, f'{eid}{"-municipal" if municipal_only else ""}.csv.gz')
    with gzip.open(f, 'wt', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['election', 'election_name', 'date', 'type', 'country', 'level', 'code', 'name', 'party', 'europarty',
                    'votes', 'share', 'source', 'lookup'])
        w.writerows(rows)
    print(f'{eid}: {len(rows)} rows written to {f}' + (f'; regions not matched: {skipped}' if skipped else ''))


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    main(args[0], args[1], '--municipal-only' in sys.argv)
