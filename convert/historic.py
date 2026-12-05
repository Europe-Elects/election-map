"""National-parliament and European Parliament results since 1945 -> raw/historic/

Three open datasets, used in this order for each election (the first that has it wins):

  EU-NED   European NUTS-level Election Dataset (Schraff, Vergioglou & Demirci 2022; NUTS 2024 edition by
           Demirci & Schraff). National elections 1983-2025 and EP elections 1987-2019 by NUTS region.
  CLEA     Constituency-Level Elections Archive (Kollman, Hicken, Caramani, Backer, Lublin, Selway & Gibson),
           lower chambers, release 2025-10-15. Constituency results since 1945; constituencies that match NUTS
           regions are put on the regional map, otherwise the election is shown at country level.
  ParlGov  Döring, Huber & Manow, CC0. National vote shares (EP 1979-1989 and gaps), plus the exact election
           dates the other two datasets lack.

Party names come from Party Facts (Döring & Regel) where the dataset links them; Europarties and ideologies are
filled in from the party mastersheet at build time, by the names in the `lookup` column.

Elections already in raw/ from better sources (EP 2019/2024 by municipality, Hungary 2022 …) are skipped:
see SKIP below.

Output: one file per country, raw/historic/<CC>.csv.gz, and raw/historic/EP.csv.gz.

Usage: python3 convert/historic.py <EU-NED folder> <CLEA .RData or .pkl> <ParlGov csv folder> <Party Facts repo> [raw dir]
                                  [psephology.db]

The last, optional input is UK Parliament's results database (github.com/ukparliament/psephology-datasette,
psephology.db): it adds UK general elections since 2010 by region and places older UK constituencies in regions.
"""
import csv, gzip, json, os, re, sys, unicodedata
from collections import defaultdict
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
from geo_match import topo_features

SRC_EUNED = 'EU-NED (Schraff, Vergioglou & Demirci 2022; Demirci & Schraff, NUTS 2024 edition)'
SRC_CLEA = 'CLEA Lower Chamber Elections Archive (Kollman et al., release 2025-10-15)'
SRC_PARLGOV = 'ParlGov (Döring, Huber & Manow, CC0)'

# Elections already in raw/ from other sources: (country, type, date)
SKIP = {('HU', 'national', '2022-04-03'), ('NO', 'national', '2025-09-08'), ('SI', 'national', '2026-03-22'),
        ('LI', 'national', '2025-02-09')}
SKIP_EP_YEARS = {2019, 2024}            # BLUE_EP, by municipality
SKIP_COUNTRY_TYPE = {('ME', 'national')}  # Montenegro: own series in raw/

COUNTRY = {  # dataset country names / ISO3 -> (Eurostat code, English name)
    'Austria': 'AT', 'Belgium': 'BE', 'Bulgaria': 'BG', 'Croatia': 'HR', 'Cyprus': 'CY', 'Czechia': 'CZ',
    'Czech Republic': 'CZ', 'Denmark': 'DK', 'Estonia': 'EE', 'Finland': 'FI', 'France': 'FR', 'Germany': 'DE',
    'Greece': 'EL', 'Hungary': 'HU', 'Iceland': 'IS', 'Ireland': 'IE', 'Italy': 'IT', 'Latvia': 'LV',
    'Liechtenstein': 'LI', 'Lithuania': 'LT', 'Luxembourg': 'LU', 'Malta': 'MT', 'Netherlands': 'NL', 'Norway': 'NO',
    'Poland': 'PL', 'Portugal': 'PT', 'Romania': 'RO', 'Slovakia': 'SK', 'Slovenia': 'SI', 'Spain': 'ES',
    'Sweden': 'SE', 'Switzerland': 'CH', 'Turkey': 'TR', 'United Kingdom': 'UK', 'UK': 'UK', 'Albania': 'AL',
    'Montenegro': 'ME', 'North Macedonia': 'MK', 'Macedonia': 'MK', 'Serbia': 'RS',
    'Bosnia and Herzegovina': 'BA', 'Kosovo': 'XK', 'Moldova': 'MD', 'Ukraine': 'UA',
}
ISO3 = {'AUT': 'AT', 'BEL': 'BE', 'BGR': 'BG', 'CHE': 'CH', 'CYP': 'CY', 'CZE': 'CZ', 'DEU': 'DE', 'DNK': 'DK',
        'ESP': 'ES', 'EST': 'EE', 'FIN': 'FI', 'FRA': 'FR', 'GBR': 'UK', 'GRC': 'EL', 'HRV': 'HR', 'HUN': 'HU',
        'IRL': 'IE', 'ISL': 'IS', 'ITA': 'IT', 'LTU': 'LT', 'LUX': 'LU', 'LVA': 'LV', 'MLT': 'MT', 'NLD': 'NL',
        'NOR': 'NO', 'POL': 'PL', 'PRT': 'PT', 'ROU': 'RO', 'SVK': 'SK', 'SVN': 'SI', 'SWE': 'SE', 'TUR': 'TR'}
NAME = {'AT': 'Austria', 'BE': 'Belgium', 'BG': 'Bulgaria', 'HR': 'Croatia', 'CY': 'Cyprus', 'CZ': 'Czechia',
        'DK': 'Denmark', 'EE': 'Estonia', 'FI': 'Finland', 'FR': 'France', 'DE': 'Germany', 'EL': 'Greece',
        'HU': 'Hungary', 'IS': 'Iceland', 'IE': 'Ireland', 'IT': 'Italy', 'LV': 'Latvia', 'LI': 'Liechtenstein',
        'LT': 'Lithuania', 'LU': 'Luxembourg', 'MT': 'Malta', 'NL': 'Netherlands', 'NO': 'Norway', 'PL': 'Poland',
        'PT': 'Portugal', 'RO': 'Romania', 'SK': 'Slovakia', 'SI': 'Slovenia', 'ES': 'Spain', 'SE': 'Sweden',
        'CH': 'Switzerland', 'TR': 'Türkiye', 'UK': 'United Kingdom', 'AL': 'Albania', 'ME': 'Montenegro',
        'MK': 'North Macedonia', 'RS': 'Serbia', 'BA': 'Bosnia and Herzegovina', 'XK': 'Kosovo', 'MD': 'Moldova',
        'UA': 'Ukraine'}
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
          'November', 'December']

# Election dates after ParlGov's coverage (first round where there are two)
EXTRA_DATES = {
    ('AT', 'national'): ['2024-09-29'], ('BE', 'national'): ['2024-06-09'],
    ('BG', 'national'): ['2024-06-09', '2024-10-27'], ('HR', 'national'): ['2024-04-17'],
    ('FR', 'national'): ['2024-07-07'], ('DE', 'national'): ['2025-02-23'], ('IE', 'national'): ['2024-11-29'],
    ('LT', 'national'): ['2024-10-13'], ('LU', 'national'): ['2023-10-08'], ('MT', 'national'): ['2022-03-26'],
    ('NL', 'national'): ['2023-11-22', '2025-10-29'], ('PL', 'national'): ['2023-10-15'],
    ('PT', 'national'): ['2024-03-10', '2025-05-18'], ('RO', 'national'): ['2024-12-01'],
    ('SK', 'national'): ['2023-09-30'], ('ES', 'national'): ['2023-07-23'], ('CH', 'national'): ['2023-10-22'],
    ('DK', 'national'): ['2022-11-01'], ('EL', 'national'): ['2023-05-21', '2023-06-25'],
    ('UK', 'national'): ['2024-07-04'], ('IS', 'national'): ['2024-11-30'], ('SE', 'national'): ['2022-09-11'],
    ('FI', 'national'): ['2023-04-02'], ('CZ', 'national'): ['2025-10-03'], ('EE', 'national'): ['2023-03-05'],
    ('LV', 'national'): ['2022-10-01'], ('SI', 'national'): ['2022-04-24'], ('NO', 'national'): ['2021-09-13'],
    ('CY', 'national'): ['2021-05-30'], ('IT', 'national'): ['2022-09-25'], ('HU', 'national'): ['2022-04-03'],
    ('TR', 'national'): ['2023-05-14'], ('AL', 'national'): ['2021-04-25'], ('LI', 'national'): ['2021-02-07'],
}

# ---------------------------------------------------------------------------------------------------------
# CLEA constituencies -> NUTS regions.
#   field: 'sub' (CLEA's sub-national unit) or 'cst_n' (constituency)
#   level: the NUTS level the constituencies add up to exactly
#   alias: normalised unit name -> NUTS code (for names that don't match the NUTS name)
#   years: only elections in this range (constituency systems change)
# Countries not listed (or elections whose mapped constituencies hold less than 97% of the votes) are shown at
# country level only.
CLEA_MAP = {
    'AT': dict(field='sub', level=2, alias={
        # Wahlkreise before 1971 -> Länder
        'viertel oberm manhartsberg': 'AT12', 'viertel unterm manhartsberg': 'AT12', 'viertel oberm wienerwald': 'AT12',
        'viertel unterm wienerwald': 'AT12', 'graz und umgebung': 'AT22', 'mittel und untersteier': 'AT22',
        'obersteier': 'AT22', 'oststeier': 'AT22', 'linz und umgebung': 'AT31', 'hausruckviertel': 'AT31',
        'innviertel': 'AT31', 'muhlviertel': 'AT31', 'traunviertel': 'AT31', 'wien innen ost': 'AT13',
        'wien innen west': 'AT13', 'wien nordost': 'AT13', 'wien nordwest': 'AT13', 'wien sudost': 'AT13',
        'wien sudwest': 'AT13', 'wien west': 'AT13', 'wine': 'AT13', 'salzburger land': 'AT32', 'salzburg': 'AT32', 'wien': 'AT13',
                                            'karnten': 'AT21', 'tirol': 'AT33', 'vorarlberg': 'AT34'}),
    # Belgium: before 2003 Brussels shared a constituency with Halle-Vilvoorde, across two NUTS 1 regions
    'BG': dict(field='cst_n', level=3, alias={
        'plovdivokrug': 'BG421', 'plovoid city': 'BG421', 'plovoid region': 'BG421', 'plovdiv grad': 'BG421',
        'plovdiv okrug': 'BG421', 'veliko turnovo': 'BG321', 'valiko tarnovo': 'BG321', 'khaskovo': 'BG422',
        'dobrych': 'BG332', 'grabrovo': 'BG322', 'kurdzhali': 'BG425', 'turgovishche': 'BG334',
        'stara zaroga': 'BG344', 'pazadzhic': 'BG423', 'slivem': 'BG342', 'yambul': 'BG343'}),
    'CH': dict(field='cst_n', level=3, alias={
        'appenzell inner rhoden': 'CH054', 'appenzell ausser rhoden': 'CH053', 'appenzell innerrhoden': 'CH054',
        'appenzell ausserrhoden': 'CH053', 'basel land': 'CH032', 'basel stadt': 'CH031', 'bern': 'CH021',
        'berne': 'CH021', 'freiburg fribourg': 'CH022', 'fribourg': 'CH022', 'geneva': 'CH013', 'geneve': 'CH013',
        'genf': 'CH013', 'grisons': 'CH056', 'graubunden': 'CH056', 'lucerne': 'CH061', 'luzern': 'CH061',
        'neuchatel': 'CH024', 'neuenburg': 'CH024', 'st gallen': 'CH055', 'st gall': 'CH055', 'thurgau': 'CH057',
        'ticino': 'CH070', 'tessin': 'CH070', 'unterwalden nid dem wald': 'CH065', 'nidwalden': 'CH065',
        'unterwalden ob dem wald': 'CH064', 'obwalden': 'CH064', 'valais': 'CH012', 'wallis': 'CH012',
        'graubunden grigioni': 'CH056', 'schaffausen': 'CH052', 'vaud': 'CH011', 'waadt': 'CH011', 'zug': 'CH066', 'zurich': 'CH040', 'jura': 'CH025', 'uri': 'CH062',
        'schwyz': 'CH063', 'glarus': 'CH051', 'schaffhausen': 'CH052', 'solothurn': 'CH023', 'aargau': 'CH033'}),
    'DE': dict(field='sub', level=1, tier='list'),
    'ES': dict(field='cst_n', level=2, alias={
        'coruna la': 'ES111', 'guipcuzcoa': 'ES212', 'palmas las': 'ES70', 'santander cantabria': 'ES130',
        'castellon de la plana': 'ES522', 'logrono la rioja': 'ES230',
        'alava': 'ES211', 'araba': 'ES211', 'guipuzcoa': 'ES212', 'gipuzkoa': 'ES212', 'vizcaya': 'ES213',
        'bizkaia': 'ES213', 'la coruna': 'ES111', 'a coruna': 'ES111', 'coruna': 'ES111', 'orense': 'ES113',
        'ourense': 'ES113', 'gerona': 'ES512', 'girona': 'ES512', 'lerida': 'ES513', 'lleida': 'ES513',
        'baleares': 'ES53', 'illes balears': 'ES53', 'islas baleares': 'ES53', 'las palmas': 'ES70',
        'santa cruz de tenerife': 'ES70', 'tenerife': 'ES70', 'ceuta': 'ES630', 'melilla': 'ES640',
        'navarra': 'ES220', 'navarre': 'ES220', 'la rioja': 'ES230', 'rioja': 'ES230', 'logrono': 'ES230',
        'asturias': 'ES120', 'oviedo': 'ES120', 'cantabria': 'ES130', 'santander': 'ES130', 'madrid': 'ES300',
        'murcia': 'ES620', 'castellon': 'ES522', 'castello': 'ES522', 'alicante': 'ES521', 'alacant': 'ES521',
        'valencia': 'ES523', 'avila': 'ES411', 'leon': 'ES413', 'jaen': 'ES616', 'cadiz': 'ES612',
        'cordoba': 'ES613', 'malaga': 'ES617', 'almeria': 'ES611', 'caceres': 'ES432', 'badajoz': 'ES431'}),
    'FR': dict(field='sub', level=3, alias={'alpes de provence': 'FRL01', 'basses alpes': 'FRL01',
                                            'seine inferieure': 'FRD22', 'loire inferieure': 'FRG01',
                                            'charente inferieure': 'FRI32', 'basses pyrenees': 'FRI15',
                                            'cotes du nord': 'FRH01', 'cotes d armor': 'FRH01',
                                            'territoire de belfort': 'FRC24', 'corse du sud': 'FRM01',
                                            'haute corse': 'FRM02', 'corse': 'FRM0'}),
    # Italy: Trentino-Alto Adige is two NUTS 2 regions, so it stays off the regional map (about 1.5% of votes)
    'IT': dict(field='sub', level=2, alias={'valle d aosta': 'ITC2', 'friuli venezia giulia': 'ITH4',
                                            'emilia romagna': 'ITH5'}),
    'RO': dict(field='cst_n', level=3, alias={'bucuresti': 'RO321', 'bucharest': 'RO321', 'municipiul bucuresti': 'RO321'}),
    'AL': dict(field='sub', level=3),
    'SE': dict(field='cst_n', level=3, strip=r'\b(lans?|county|kommuns?|municipality|stad|norra|sodra|ostra|vastra|'
                                                r'north|south|east|west|and|och)\b',
               patterns=[(r'goteborg|gothenburg|bohus|skaraborg|alvsborg|vastra gotaland|v.stra g.taland', 'SE232'),
                         (r'malmo|skane|kristianstad|fyrstads', 'SE224'), (r'stockholm', 'SE110'),
                         (r'kopparberg|dalarna', 'SE312'), (r'norr?bott', 'SE332')]),
    # Norway: fylker (and, until 1949, town constituencies) -> NUTS 2
    'NO': dict(field='cst_n', level=2, patterns=[
        (r'^byer i akershus og oestfold$', 'NO08'), (r'^byer i telemark og aust agder$', 'NO09'),
        (r'^byer i norland troms og finnmark$', 'NO07'), (r'akershus', 'NO084'), (r'oestfold|ostfold', 'NO083'),
        (r'oslo|kristiania', 'NO081'), (r'buskerud', 'NO085'), (r'vestfold', 'NO093'), (r'telemark', 'NO094'),
        (r'^(byer i )?(aust|vest) agder$', 'NO092'), (r'hedmark|opp?land', 'NO020'), (r'moere|more og romsdal', 'NO0A3'),
        (r'rogaland', 'NO0A1'), (r'bergen|hordaland|sogn og fjordane', 'NO0A2'), (r'troendelag|trondelag', 'NO060'),
        (r'^nordland$', 'NO071'), (r'troms', 'NO072'), (r'finnmark', 'NO073')]),
    # --- approximate: constituencies assigned to the region holding most of their voters ---
    # Belgium: arrondissements -> provinces; Brussels-Halle-Vilvoorde counted as Brussels
    'BE': dict(field='cst_n', level=2, approx=True, patterns=[
        (r'brussel|bruxelles', 'BE10'), (r'antwerp|anvers|malines|mechelen|turnhout', 'BE21'),
        (r'hasselt|tongres|tongeren|maaseik|maeseyck|limburg', 'BE22'),
        (r'alost|aalst|audenaarde|oudenaarde|gand|gent|eeklo|saint nicolas|sint nik|termonde|dendermonde|east flanders', 'BE23'),
        (r'louvain|leuven|flemish brabant', 'BE24'),
        (r'bruges|brugge|courtrai|kortrijk|kortijk|roulers|roeselare|tielt|furnes|veurne|ypres|ieper|ostende|west flanders', 'BE25'),
        (r'nivelles|nijvel|walloon brabant', 'BE31'),
        (r'charleroi|thuin|mons|bergen|soignes|zinnik|tournai|doornik|hainaut', 'BE32'),
        (r'liege|luik|huy|hoei|waremme|verviers', 'BE33'), (r'arlon|marche|bastogne|neufch|virton|luxembourg', 'BE34'),
        (r'namur|namen|dinant|philippeville', 'BE35')]),
    # Denmark: amtskredse / storkredse -> regions (Vejle and Viborg amter were later split)
    'DK': dict(field='cst_n', level=2, approx=True, patterns=[
        (r'k(o|oe)benhavn|frederiksberg|frederiksborg|nordsjaelland|b(o|on)rnholm|(o|oe)stre storkreds|s(o|oe)ndre storkreds|vestre storkreds|hovedstaden', 'DK01'),
        (r'holbaek|sor(o|oe)|praest|maribo|roskilde|storstr|vestsjaell|vestjaell|^sjaelland|sjaellands storkreds', 'DK02'),
        (r'^fyn|fyns|odense|svendborg|sydjylland|haderslev|s(o|oe)nderjylland|ribe|vejle', 'DK03'),
        (r'aarhus|arhus|randers|skanderborg|ring?k(o|oe)bing|viborg|vestjylland|(o|oe)stjylland', 'DK04'),
        (r'aalborg|hj(o|oe)rring|thisted|nordjylland', 'DK05')]),
    # Finland: vaalipiirit -> NUTS 2 (Vaasa counted as Länsi-Suomi, although Keski-Pohjanmaa is not)
    'FI': dict(field='cst_n', level=2, approx=True, patterns=[
        (r'helsinki|uusimaa|uudenmaan', 'FI1B'), (r'ahvenan|ahvenmnaan|aland', 'FI20'),
        (r'turun porin laanin pohj|satakunta', 'FI19'), (r'turun porin laanin etel|tutun porin|varsinais', 'FI1C'),
        (r'hameen laanin pohj|pirkanmaa', 'FI19'), (r'hameen laanin etel|^hame', 'FI1C'),
        (r'kymen|kymi|south ?east|kaakkois', 'FI1C'), (r'keski suomen|central finland', 'FI19'), (r'vaasa', 'FI19'),
        (r'mikkeli|etela savo|south savo|kuopio|pohjois savo|north savo|karjala|karialan|karelia|savo', 'FI1D'),
        (r'oulu|lapland|lapin|lappi', 'FI1D')]),
    # Portugal: districts -> NUTS 2 (Lisbon and Setúbal districts reach into neighbouring regions)
    'PT': dict(field='cst_n', level=2, approx=True, patterns=[
        (r'viana|braga|porto|vila real', 'PT11'), (r'aveiro|coimbra|viseu|guarda|castelo branco|leiria', 'PT19'),
        (r'lisboa', 'PT1A'), (r'set.?u?.?bal', 'PT1B'), (r'santar', 'PT1D'), (r'portalegre|vora|beja', 'PT1C'),
        (r'faro', 'PT15'), (r'a.?c.?ores', 'PT20'), (r'madeira', 'PT30')]),
    # Greece: nomoi -> NUTS 2 regions
    'EL': dict(field='cst_n', level=2, approx=True, patterns=[(r'\b(' + s + ')', c) for c, s in [
        ('EL30', 'attic|athen|athin|piraeus|peirai|piraias|pireaus|pire|attiki'),
        ('EL41', 'lesb|lesv|samo|chio|khio|lemnos|limnos|ikaria'),
        ('EL42', 'cyclad|kyklad|dodecan|dodekan|rhodes|rodos'),
        ('EL43', 'crete|kriti|irakl|herakl|lasith|rethym|rethim|chani|khani|hania|canea|kanea'),
        ('EL51', 'evro|xanth|xanti|rodop|rhodop|rodhop|drama|kaval'),
        ('EL52', 'thessalon|salonik|imath|veria|veroia|kilkis|pella|pieri|katerini|serr|chalkid|khalkid'),
        ('EL53', 'kozan|greven|geven|kastori|florin'),
        ('EL54', 'arta|prevez|thesprot|ioannin|yannin|yanin|janin'),
        ('EL61', 'kardit|trikal|laris|magnes|magnis|volos'),
        ('EL62', 'zante|zakyn|corfu|kerky|kefal|cephal|lefka|levka|leyka|leukas|ithac'),
        ('EL63', 'aetol|aitol|achai|akhai|ilia|ileia|elis|patra'),
        ('EL64', 'boeot|beot|voiot|viot|thebe|euboe|evvoi|eyvoi|evia|khalkis|chalkis|karyst|evrytan|evritan|eyrytan|eurytan|phthiot|fthiot|phoc|fokid|fokis'),
        ('EL65', 'argol|arkad|arcad|mantin|corinth|korinth|lakon|lacon|laced|messin|messen|kalamat')]]),
    # Ireland: Dáil constituencies -> NUTS 2, by the first county in the name
    'IE': dict(field='cst_n', level=2, approx=True, patterns=[
        (r'dublin|laoghaire|loaghaire|kildare|meath|wicklow|louth|laois|leix|offaly|longford|westmeath', 'IE06'),
        (r'galway|mayo|roscommon|sligo|leitrim|donegal|cavan|monaghan', 'IE04'),
        (r'clare|limerick|tipperary|carlow|kilkenny|waterford|wexford|cork|kerry', 'IE05')]),
    'SK': dict(field='cst_n', level=2, alias={
        'hlavne mesto sr bratislava': 'SK01', 'bratislava': 'SK01', 'zapadoslovensky kraj': 'SK02',
        'stredoslovensky kraj': 'SK03', 'vychodoslovensky kraj': 'SK04'}),
}

PRE_1990_WEST = {'DE'}      # name prefix before reunification


def nm(s):
    s = str(s or '').translate(str.maketrans({'ø': 'o', 'Ø': 'O', 'æ': 'ae', 'Æ': 'AE', 'ß': 'ss', 'ł': 'l', 'Ł': 'L',
                                              'đ': 'd', 'Đ': 'D', 'ı': 'i'}))
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def nuts_index(geo_dir):
    idx = defaultdict(list)
    for l in '123':
        t = json.load(open(os.path.join(geo_dir, 'nuts', f'{l}.json'), encoding='utf-8'))
        for p, _ in topo_features(t, 'nutsrg'):
            idx[p['id'][:2]].append((p['id'], nm(p['na'])))
    return idx


def clean_party(s):
    s = str(s or '').strip()
    if re.fullmatch(r'(?:[A-ZÄÖÜ]\s){1,}[A-ZÄÖÜ]', s):      # "C D U" -> "CDU"
        s = s.replace(' ', '')
    if s.islower():
        s = ' '.join(w if len(w) <= 3 and w in ('de', 'di', 'la', 'le', 'of', 'and', 'the', 'et', 'und', 'i')
                     else w[:1].upper() + w[1:] for w in s.split())
    return s


class PartyFacts:
    def __init__(self, repo):
        core = pd.read_csv(os.path.join(repo, 'import', 'elecglob', 'partyfacts-core-parties.csv'), low_memory=False)
        self.names = {int(r.partyfacts_id): (str(r.name_short) if pd.notna(r.name_short) else '',
                                             str(r.name) if pd.notna(r.name) else '',
                                             str(r.name_english) if pd.notna(r.name_english) else '')
                      for r in core.itertuples()}
        clea = pd.read_csv(os.path.join(repo, 'import', 'clea', 'partyfacts-clea.csv'))
        self.clea = dict(zip(clea.dataset_party_id.astype(int), clea.partyfacts_id.astype(int)))

    def get(self, pfid):
        try:
            return self.names.get(int(pfid))
        except (TypeError, ValueError):
            return None


class Dates:
    def __init__(self, parlgov_dir):
        v = pd.read_csv(os.path.join(parlgov_dir, 'view_election.csv')).drop_duplicates('election_id')
        self.d = defaultdict(set)
        for r in v.itertuples():
            cc = ISO3.get(r.country_name_short)
            if cc:
                self.d[(cc, 'national' if r.election_type == 'parliament' else 'EP')].add(r.election_date)
        for k, ds in EXTRA_DATES.items():
            self.d[k] |= set(ds)
        self.missing = set()

    def find(self, cc, typ, year, month=None):
        c = sorted(x for x in self.d[(cc, typ)] if x[:4] == str(year) and (month is None or int(x[5:7]) == month))
        return c or None


class Writer:
    def __init__(self, out):
        self.out = out; os.makedirs(out, exist_ok=True); self.n = 0; self.ids = {}; self.files = set()

    def write(self, eid, name, date, typ, rows, source):
        """rows: (country, level, code, region name, party, lookup, votes, share)"""
        if typ == 'national' and rows:
            date = first_round(rows[0][0], date)[0]
        # one file per country (and one for the European Parliament), so the folder stays small enough to
        # upload through GitHub's web page (100 files at a time)
        fname = 'EP' if typ == 'EP' else rows[0][0] if rows else 'XX'
        with gzip.open(os.path.join(self.out, f'{fname}.csv.gz'), 'at', encoding='utf-8', newline='') as fh:
            w = csv.writer(fh)
            if fname not in self.files:
                self.files.add(fname)
                w.writerow(['election', 'election_name', 'date', 'type', 'country', 'level', 'code', 'name', 'party',
                            'europarty', 'votes', 'share', 'source', 'lookup', 'ideology_fallback'])
            for cc, lvl, code, rname, party, lookup, votes, share, *fb in rows:
                w.writerow([eid, name, date, typ, cc, lvl, code, rname, party, '',
                            '' if votes is None else (int(votes) if float(votes).is_integer() else votes),
                            '' if share is None else share, source, lookup, fb[0] if fb else ''])
                self.n += 1
        self.ids[eid] = name


# ParlGov party families -> ideology labels, used only where the mastersheet has no ideology for a party (mostly
# parties that no longer exist). The pairs follow what the mastersheet itself gives parties of each family; ParlGov's
# left-right score splits communists (Far-left / Left-wing) and the radical right (Far-right / Right-wing).
# Special-issue, unclassified and electoral-alliance families stay blank.
FAMILY_IDEOLOGY = {'soc': 'Centre-left', 'lib': 'Liberalism', 'chr': 'Centre-right', 'con': 'Centre-right',
                   'eco': 'Green politics', 'agr': 'Agrarianism', 'com': 'Left-wing', 'right': 'Right-wing'}


class Families:
    def __init__(self, parlgov_dir, pf_repo):
        vp = pd.read_csv(os.path.join(parlgov_dir, 'view_party.csv'))
        self.pg = {int(r.party_id): (r.family_name_short, r.left_right) for r in vp.itertuples()}
        m = pd.read_csv(os.path.join(pf_repo, 'import', 'mapp', 'partyfacts-parlgov.csv'))
        m = m.dropna()
        self.pf = dict(zip(m.partyfacts_id.astype(int), m.parlgov_id.astype(int)))

    def ideology(self, parlgov_id=None, partyfacts_id=None):
        try:
            pid = int(parlgov_id) if parlgov_id is not None and not pd.isna(parlgov_id) else self.pf.get(int(partyfacts_id))
        except (TypeError, ValueError):
            return ''
        fam, lr = self.pg.get(pid, (None, None))
        if fam == 'com':
            return 'Far-left' if pd.notna(lr) and lr <= 1.3 else 'Left-wing'
        if fam == 'right':
            return 'Far-right' if pd.notna(lr) and lr >= 8.8 else 'Right-wing'
        return FAMILY_IDEOLOGY.get(fam, '')


def first_round(cc, date):
    """ParlGov dates French elections by their second round; the results here are first-round votes."""
    if cc == 'FR' and date >= '1958' and date[:4] != '1986' and len(date) == 10:
        import datetime
        return (datetime.date.fromisoformat(date) - datetime.timedelta(days=7)).isoformat(), ' (first round)'
    return date, ''


def election_name(cc, typ, date, same_year_count):
    y = date[:4]
    if typ == 'EP':
        return f'{NAME[cc]} · European Parliament · {y}' if cc else f'European Parliament · {y}'
    country = 'West Germany' if cc in PRE_1990_WEST and date < '1990-10-03' else NAME[cc]
    extra = f' ({MONTHS[int(date[5:7]) - 1]})' if same_year_count > 1 else ''
    return f'{country} · National parliament · {y}{extra}{first_round(cc, date)[1]}'


EP_DATES = {1979: '1979-06-10', 1984: '1984-06-17', 1989: '1989-06-18', 1994: '1994-06-12', 1999: '1999-06-13',
            2004: '2004-06-13', 2009: '2009-06-07', 2014: '2014-05-25'}


def ep_id(cc, year, dates):
    """Common EP elections share one id across countries; accession-year elections are their own."""
    if year in EP_DATES:
        return f'ep{year}', f'European Parliament · {year}', EP_DATES[year]
    ds = dates.find(cc, 'EP', year)
    d = ds[0] if ds else f'{year}-01-01'
    return f'ep{year}-{cc.lower()}', f'{NAME[cc]} · European Parliament · {year}', d


# ---------------------------------------------------------------------------------------------------------
# ---------------------------------------------------------------------------------------------------------
# United Kingdom. Regions (NUTS 1, 2016 edition: the 9 English regions, Wales, Scotland, Northern Ireland).
UK_REGION = {'E12000001': 'UKC', 'E12000002': 'UKD', 'E12000003': 'UKE', 'E12000004': 'UKF', 'E12000005': 'UKG',
             'E12000006': 'UKH', 'E12000007': 'UKI', 'E12000008': 'UKJ', 'E12000009': 'UKK'}
UK_COUNTRY = {4: 'UKN', 5: 'UKM', 6: 'UKL'}
# Counties and towns of older constituencies that today's constituency names don't give away
UK_EXTRA = {
    'UKC': 'durham northumberland gateshead gatehead tynemouth hartlepool teesside cleveland stockton middlesbrough',
    'UKD': 'lancashire cheshire cumberland westmorland accrington bury bebington birkenhead birkenead davyhulme '
           'merseyside manchester liverpool salford bootle wirral furness barrow newton ormskirk westhoughton ince farnworth huyton leigh knutsford northwich',
    'UKE': 'yorkshire brighouse spenborough boothferry humberside hull scaraborough schipley',
    'UKF': 'derbyshire derby nottinghamshire nottingham leicestershire northamptonshire lincolnshire rutland beeston '
           'belper carlton ilkeston',
    'UKG': 'staffordshire warwickshire worcestershire shropshire salop herefordshire bilston wolverhampton birmingham leek kidderminster',
    'UKH': 'essex suffolk norfolk cambridgeshire hertfordshire bedfordshire huntingdonshire huntingdon sudbury woodbridge eye',
    'UKI': 'london middlesex bethnal benthal barons hackney islington lambeth southwark',
    'UKJ': 'kent surrey sussex hampshire berkshire buckinghamshire oxfordshire wight chertsey gravesend petersfield forest oxon',
    'UKK': 'devon cornwall somerset dorset wiltshire gloucestershire gloucester bristol bodmin bournemouth bornemouth wells glouchestershire',
    'UKL': 'glamorgan monmouth monmouthshire carmarthen pembroke cardigan caernarvon carnarvon denbigh flint merioneth '
           'montgomery brecon radnor anglesey',
    'UKM': 'aberdeenshire aberdeen angus ayrshire argyll banffshire dumfries fife inverness lanark lanarkshire midlothian '
           'renfrew renfrewshire perth perthshire stirling stirlingshire galloway kinross moray orkney shetland caithness '
           'sutherland roxburgh peebles dunbartonshire dumbarton kincardine lothian clackmannan selkirk',
    'UKN': 'antrim armagh down fermanagh londonderry tyrone ulster belfast'}


def uk_gazetteer(db):
    """Word -> region, from the names of every constituency since 1997 in Parliament's database (words that
    occur in one region only), plus the counties and towns above."""
    import sqlite3
    c = sqlite3.connect(db)
    stop = set('and the of with north south east west central mid upper lower inner outer city borough county st '
               'great little new old on upon under in'.split())
    gaz = defaultdict(set)
    for name, rc, cid in c.execute('select ca.name, er.geographic_code, ca.country_id from constituency_areas ca '
                                   'left join english_regions er on er.id = ca.english_region_id'):
        code = UK_REGION.get(rc) or UK_COUNTRY.get(cid)
        for t in nm(name).split():
            if code and t not in stop and len(t) > 2:
                gaz[t].add(code)
    gaz = {t: next(iter(v)) for t, v in gaz.items() if len(v) == 1}
    for code, words in UK_EXTRA.items():
        for w in words.split():
            gaz[w] = code
    def region(unit):
        sub, name = unit.split('||', 1)
        s = nm(sub)
        if s.startswith('scotland'): return 'UKM'
        if s.startswith('wales'): return 'UKL'
        if 'northern ireland' in s: return 'UKN'
        if 'london' in s and 'excluding' not in s: return 'UKI'
        for t in nm(name).split():
            if t in gaz: return gaz[t]
        return None
    return region


def uk_from_db(db, W, pf, fam, covered):
    """General elections in Parliament's results database (2010 onwards) that EU-NED doesn't have, by region."""
    import sqlite3
    c = sqlite3.connect(db)
    q = '''select ge.polling_on, er.geographic_code, ca.country_id, coalesce(pp.abbreviation, ''), coalesce(pp.name, ''),
                  cand.is_standing_as_independent, cand.is_standing_as_commons_speaker, sum(cand.vote_count)
           from general_elections ge join elections e on e.general_election_id = ge.id
           join constituency_groups cg on cg.id = e.constituency_group_id
           join constituency_areas ca on ca.id = cg.constituency_area_id
           left join english_regions er on er.id = ca.english_region_id
           join candidacies cand on cand.election_id = e.id
           left join certifications ce on ce.candidacy_id = cand.id and ce.adjunct_to_certification_id is null
           left join political_parties pp on pp.id = ce.political_party_id
           where ge.is_notional = 0 group by 1, 2, 3, 4, 5, 6, 7'''
    by = defaultdict(list)
    for date, rc, cid, abbr, name, ind, spk, v in c.execute(q):
        by[date].append((UK_REGION.get(rc) or UK_COUNTRY.get(cid), abbr, name, ind, spk, v or 0))
    for date, rows in sorted(by.items()):
        if ('UK', 'national', date) in covered:
            continue
        out = []
        for code, abbr, name, ind, spk, v in rows:
            if not code or not v:
                continue
            party = 'Speaker' if spk else 'Independents' if ind or not name else (abbr or name)
            # Parliament writes "Liberal Democrat", "Green Party": the sheet may have "Liberal Democrats"
            look = '|'.join(x for x in dict.fromkeys((abbr, name, name + 's' if name else '')) if x) if party not in ('Speaker', 'Independents') else party
            out.append(('UK', '1', code, code, party, look, v, None))
        W.write(f'uk-nat-{date}', election_name('UK', 'national', date, 1), date, 'national', out,
                'UK Parliament election results (House of Commons Library, Open Parliament Licence)')
        covered.add(('UK', 'national', date))


def main(ened_dir, clea_file, parlgov_dir, pf_repo, raw='raw', uk_db=None):
    out = os.path.join(raw, 'historic')
    if os.path.isdir(out):
        for f in os.listdir(out):
            os.remove(os.path.join(out, f))
    W, dates, pf = Writer(out), Dates(parlgov_dir), PartyFacts(pf_repo)
    fam = Families(parlgov_dir, pf_repo)
    nuts = nuts_index(os.path.join(HERE, '..', 'geo'))
    covered = set()          # (cc, type, date) written by an earlier source
    clea_ep_unused = 0

    def plabel(abbr, native, english, pfid):
        n = pf.get(pfid)
        abbr, native, english = [x if isinstance(x, str) else '' for x in (abbr, native, english)]
        names = [x for x in ((n[0], n[1], n[2]) if n else ()) + (abbr, native, english) if x and x != 'nan']
        if str(abbr).upper() == 'OTHER':
            return 'Others', ''
        disp = (n[0] if n and n[0] else '') or abbr or english or native
        seen = []
        for x in names:
            if x not in seen:
                seen.append(x)
        return clean_party(disp), '|'.join(seen)

    pgv = pd.read_csv(os.path.join(parlgov_dir, 'view_election.csv'))
    pgv['cc'] = pgv.country_name_short.map(ISO3)
    # ---- UK Parliament database (2010 onwards, by region): official results, and EU-NED's UK 2019 file has
    # Labour's and the Liberal Democrats' votes swapped ----
    if uk_db:
        uk_from_db(uk_db, W, pf, fam, covered)

    # ---- EU-NED national ----
    n = pd.read_csv(os.path.join(ened_dir, 'eu_ned_national_nuts2024.csv'), low_memory=False)
    n['cc'] = n.country.map(COUNTRY)
    for (cc, ylab), g in n.groupby(['cc', 'year']):
        m = re.match(r'(\d{4})(?:\s*\((\w+)\.?\))?', str(ylab))
        year, mon = int(m.group(1)), m.group(2)
        month = next((i + 1 for i, x in enumerate(MONTHS) if mon and x.lower().startswith(mon.lower()[:3])), None)
        ds = dates.find(cc, 'national', year, month)
        if not ds:
            dates.missing.add((cc, ylab)); continue
        date = ds[0]
        if len(ds) > 1:
            # two elections that year and EU-NED doesn't say which: pick the one whose national result matches
            tot = g.groupby('party_abbreviation').partyvote.sum()
            top = sorted(100 * tot / tot.sum(), reverse=True)[:3]
            def dist(dd):
                p = pgv[(pgv.election_type == 'parliament') & (pgv.election_date == dd) & (pgv.cc == cc)]
                ref = sorted(p.vote_share.dropna(), reverse=True)[:3]
                return sum(abs(a - b) for a, b in zip(top, ref)) if len(ref) == 3 else 99
            date = min(ds, key=dist)
        if (cc, 'national', date) in covered:
            continue
        if (cc, 'national', date) in SKIP or (cc, 'national') in SKIP_COUNTRY_TYPE:
            covered.add((cc, 'national', date)); continue
        same = len([x for x in dates.d[(cc, 'national')] if x[:4] == str(year)])
        eid = f'{cc.lower()}-nat-{date}'
        rows = []
        for r in g.itertuples():
            if pd.isna(r.partyvote) or pd.isna(r.nuts2024):
                continue
            party, lookup = plabel(r.party_abbreviation, r.party_native, r.party_english, r.partyfacts_id)
            rows.append((cc, str(r.nutslevel), r.nuts2024, r.regionname.title() if r.regionname.isupper() else r.regionname,
                         party, lookup, r.partyvote, None, fam.ideology(partyfacts_id=r.partyfacts_id)))
        W.write(eid, election_name(cc, 'national', date, same), date, 'national', rows, SRC_EUNED)
        covered.add((cc, 'national', date))

    # ---- EU-NED European Parliament (NUTS 2016 -> 2024 through the national file's crosswalk) ----
    xw = n.dropna(subset=['nuts2016', 'nuts2024']).groupby('nuts2016').nuts2024.agg(lambda s: sorted(set(s)))
    xw = {k: v[0] for k, v in xw.items() if len(v) == 1}
    e = pd.read_csv(os.path.join(ened_dir, 'eu_ned_ep.csv'), low_memory=False)
    e['cc'] = e.country.map(COUNTRY)
    for (cc, year), g in e.groupby(['cc', 'year']):
        year = int(year)
        if year in SKIP_EP_YEARS:
            continue
        eid, ename, date = ep_id(cc, year, dates)
        rows = []
        for r in g.itertuples():
            if pd.isna(r.partyvote) or not isinstance(r.nuts2016, str):
                continue
            code = xw.get(r.nuts2016, r.nuts2016)
            party, lookup = plabel(r.party_abbreviation, r.party_native, r.party_english, r.partyfacts_id)
            rows.append((cc, str(len(code) - 2), code, r.regionname, party, lookup, r.partyvote, None,
                         fam.ideology(partyfacts_id=r.partyfacts_id)))
        W.write(eid, ename, date, 'EP', rows, SRC_EUNED)
        covered.add((cc, 'EP', year))

    if uk_db:
        CLEA_MAP['UK'] = dict(field='ukunit', level=1, approx=True, func=uk_gazetteer(uk_db))

    # ---- CLEA ----
    if clea_file.endswith('.pkl'):
        d = pd.read_pickle(clea_file)
    else:
        import pyreadr
        d = next(iter(pyreadr.read_r(clea_file).values()))
    d = d[d.ctr_n.isin(COUNTRY) & (d.yr >= 1945)].copy()
    d['cc'] = d.ctr_n.map(COUNTRY)
    report, unmatched = [], defaultdict(float)
    pg = pd.read_csv(os.path.join(parlgov_dir, 'view_election.csv'))
    for (cc, eidc), g in d.groupby(['cc', 'id']):
        year, month = int(g.yr.iloc[0]), int(g.mn.iloc[0]) if g.mn.iloc[0] > 0 else None
        ds = dates.find(cc, 'national', year, month) or dates.find(cc, 'national', year)
        if ds and len(ds) > 1 and month is None:
            continue
        if not ds:
            if not month:
                dates.missing.add((cc, year)); continue
            ds = [f'{year}-{month:02d}']           # day unknown: shown as month and year
        date = ds[0]
        if (cc, 'national', date) in covered or (cc, 'national', date) in SKIP or (cc, 'national') in SKIP_COUNTRY_TYPE:
            continue
        if any((cc, 'national', x) in covered for x in ds if x[:7] == date[:7]):
            continue
        g = g[g.pv1 >= 0]
        cfg = CLEA_MAP.get(cc, {})
        mixed = (g.mag == 1).any() and (g.mag > 1).any()
        if mixed and (cc in ('DE', 'HU', 'LT', 'HR', 'AL') or (cc == 'IT' and 1994 <= year <= 2001)):
            g = g[g.mag > 1]                       # list tier only in mixed-member systems
        g = g.drop_duplicates(['cst', 'pty'])
        if g.empty:
            continue
        g = g.assign(party_id=(g.ctr * 1000000 + g.pty).astype(int))
        if cfg.get('field') == 'ukunit':
            g = g.assign(ukunit=[f'{s}||{c}' for s, c in zip(g['sub'], g['cst_n'])])
        if cfg.get('field') == 'sub':           # where CLEA has no sub-national unit, the constituency name is used
            g = g.assign(sub=[c if str(s).startswith('-99') else s for s, c in zip(g['sub'], g['cst_n'])])
        # region of each constituency
        code_of = {}
        if cfg and cfg.get('field') in g:
            L = {1: 3, 2: 4, 3: 5}[cfg['level']]
            for u in g[cfg['field']].unique():
                key = nm(u)
                if cfg.get('strip'):
                    key = re.sub(cfg['strip'], ' ', key).strip()
                c = cfg['func'](u) if cfg.get('func') else cfg.get('alias', {}).get(key)
                if not c and cfg.get('patterns'):           # the pattern matching earliest in the name wins
                    hits = [(m.start(), i, code) for i, (pat, code) in enumerate(cfg['patterns'])
                            for m in [re.search(pat, nm(u))] if m]
                    c = min(hits)[2] if hits else None
                if not c:
                    for cid, na in nuts[cc]:
                        if na == key or (cfg.get('strip') and re.sub(cfg['strip'], ' ', na).strip() == key):
                            c = cid; break
                if not c:
                    toks = set(key.split())
                    best = None
                    for cid, na in nuts[cc]:
                        na2 = re.sub(cfg['strip'], ' ', na).strip() if cfg.get('strip') else na
                        nt = set(na2.split())
                        if nt and (nt <= toks):
                            if best is None or len(na2) > len(best[1]):
                                best = (cid, na2)
                    c = best[0] if best else None
                code_of[u] = c[:L] if c and len(c) >= L else None
        tot = g.pv1.sum()
        mapped = g[g[cfg['field']].map(code_of).notna()].pv1.sum() if code_of else 0
        regional = code_of and mapped / tot >= 0.97
        if code_of and not regional:
            for u, c in code_of.items():
                if not c:
                    unmatched[(cc, u)] += g[g[cfg['field']] == u].pv1.sum()
        nat = g.groupby('party_id').pv1.sum()
        p = pg[(pg.election_type == 'parliament') & (pg.election_date == date) & (pg.country_name_short.map(ISO3) == cc)]
        top_share = 100 * nat.max() / nat.sum()
        if len(p):
            report.append((cc, date, round(top_share, 1), float(p.vote_share.max()), 'regional' if regional else 'national'))
            if abs(top_share - p.vote_share.max()) > 2:
                continue                           # doesn't match the official national result: ParlGov is used
        same = len([x for x in dates.d[(cc, 'national')] if x[:4] == str(year)])
        eid = f'{cc.lower()}-nat-{date}'
        names = {}
        for pid, pname in zip(g.party_id, g.pty_n):
            if pid not in names:
                pfn = pf.get(pf.clea.get(pid))
                raw_name = clean_party(pname)
                if re.search(r'(?i)independ', str(pname)):
                    names[pid] = ('Independents', 'Independents')
                else:
                    disp = (pfn[0] or pfn[2] or pfn[1]) if pfn else raw_name
                    if '/' in disp and len(raw_name) <= 40:     # Party Facts lists all names over time: keep CLEA's
                        disp = raw_name
                    look = [x for x in ((pfn or ()) + (raw_name,)) if x]
                    names[pid] = (clean_party(disp), '|'.join(dict.fromkeys(look)))
        rows = []
        for pid, v in nat.items():
            rows.append((cc, '0', cc, NAME[cc], names[pid][0], names[pid][1], v, None, fam.ideology(partyfacts_id=pf.clea.get(pid))))
        if regional:
            gg = g.assign(code=g[cfg['field']].map(code_of)).dropna(subset=['code'])
            for (code, pid), v in gg.groupby(['code', 'party_id']).pv1.sum().items():
                rows.append((cc, str(cfg['level']), code, code, names[pid][0], names[pid][1], v, None,
                             fam.ideology(partyfacts_id=pf.clea.get(pid))))
        src = SRC_CLEA + ('; constituencies assigned to regions approximately' if regional and cfg.get('approx') else '')
        W.write(eid, election_name(cc, 'national', date, same), date, 'national', rows, src)
        covered.add((cc, 'national', date))

    # ---- ParlGov: national vote shares where nothing better exists ----
    v = pd.read_csv(os.path.join(parlgov_dir, 'view_election.csv'))
    v['cc'] = v.country_name_short.map(ISO3)
    v = v[v.cc.notna() & (v.election_date >= '1945')]
    for (cc, typ, date), g in v.groupby(['cc', 'election_type', 'election_date']):
        typ = 'national' if typ == 'parliament' else 'EP'
        year = int(date[:4])
        if typ == 'national':
            if (cc, typ, date) in covered or (cc, typ, date) in SKIP or (cc, typ) in SKIP_COUNTRY_TYPE:
                continue
            same = len([x for x in dates.d[(cc, 'national')] if x[:4] == str(year)])
            eid, ename = f'{cc.lower()}-nat-{date}', election_name(cc, typ, date, same)
        else:
            if (cc, 'EP', year) in covered or year in SKIP_EP_YEARS:
                continue
            eid, ename, date = ep_id(cc, year, dates)
        rows = [(cc, '0', cc, NAME[cc], clean_party(str(r.party_name_short).split('|')[0]),
                 '|'.join(dict.fromkeys(x for x in (r.party_name_short, r.party_name, r.party_name_english) if isinstance(x, str))),
                 None, r.vote_share, fam.ideology(parlgov_id=r.party_id)) for r in g.itertuples() if pd.notna(r.vote_share) and r.vote_share > 0]
        if rows:
            W.write(eid, ename, date, typ, rows, SRC_PARLGOV)

    print(f'{len(W.ids)} elections, {W.n} rows written to {out}/')
    if dates.missing:
        print('No date found (election left out):', sorted(dates.missing, key=str))
    bad = [r for r in report if abs(r[2] - r[3]) > 2]
    print(f'CLEA checked against ParlGov: {len(report)} elections, {len(bad)} with the largest party >2 points off (ParlGov used instead):')
    for r in bad:
        print('  ', r)
    if unmatched:
        print('CLEA units not placed on the map (election shown at country level):')
        for (cc, u), vv in sorted(unmatched.items(), key=lambda x: -x[1])[:60]:
            print(f'   {cc} {u!r} {int(vv)}')


if __name__ == '__main__':
    main(*sys.argv[1:])
