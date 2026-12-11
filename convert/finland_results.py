"""Finland: a party results file of the Ministry of Justice results service (tulospalvelu.vaalit.fi)
-> raw/fi/<election>-municipal.csv.gz

Reads the per-area party file (e.g. "parliament_2023_finland.xlsx", or the service's ";"-separated CSV in
ISO-8859-1) and writes the municipal results (area type K) with votes per party. Municipality numbers
(kuntanumero) are Finland's LAU codes, so the map matches them to Eurostat's municipal boundaries (FI_091 …).
The coarser levels of the same election come from the other sources (EU-NED / historic), so only
municipalities are written, under the same election id.

Party labels are the Finnish abbreviations (SDP, KOK, PS …), as in the rest of the Finnish data; the
Finnish, Swedish and English names go into the `lookup` column for the Europarty match. "Muut" = Others.

Usage: python3 convert/finland_results.py <results file> <out dir> <election date YYYY-MM-DD>
"""
import csv, gzip, os, sys

TYPES = {'E': ('national', 'National parliament'), 'EPV': ('EP', 'European Parliament'),
         'K': ('local', 'Municipal councils'), 'AV': ('regional', 'County councils')}
SOURCE = 'Ministry of Justice of Finland, election results service (tulospalvelu.vaalit.fi)'


def rows_of(path):
    if path.lower().endswith(('.xlsx', '.xlsm')):
        import openpyxl
        ws = openpyxl.load_workbook(path, read_only=True).active
        it = ws.iter_rows(values_only=True)
        head = [str(h or '').strip() for h in next(it)]
        for r in it:
            yield head, ['' if v is None else str(v) for v in r]
    else:
        raw = open(path, 'rb').read()
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError:
            text = raw.decode('latin-1')
        rd = csv.reader(text.splitlines(), delimiter=';')
        head = [h.strip() for h in next(rd)]
        for r in rd:
            yield head, r


def main(src, out, date):
    rows, kind = [], None
    for head, r in rows_of(src):
        ix = {h: i for i, h in enumerate(head)}
        col = lambda name, i: r[ix[name]] if name in ix else (r[i] if i < len(r) else '')
        if col('Alueen tyyppi', 3).strip() != 'K':
            continue
        kind = kind or col('Vaalilaji', 0).strip()
        code = col('Kuntanro', 2).strip().zfill(3)
        name = col('Kunnan/vaalipiirin/hv-alueen/ äänestysalueen nimi suomeksi', 13).strip()
        abbr = col('Puolueen/ryhmän nimilyhenne suomeksi', 10).strip()
        names = [col('Puolueen/ryhmän nimi suomeksi', 15).strip(), col('Puolueen/ryhmän nimi ruotsiksi', 16).strip(),
                 col('Puolueen/ryhmän nimi englanniksi', 17).strip()]
        votes = col('Äänet yhteensä lkm', 40).strip()
        if not votes or not abbr or int(float(votes)) == 0:
            continue
        party = 'Others' if abbr.lower() == 'muut' else abbr
        rows.append((code, name, party, int(float(votes)), '' if party == 'Others' else '|'.join(dict.fromkeys([abbr] + [n for n in names if n]))))
    if not rows:
        sys.exit('No municipal rows (area type K) found')
    typ, label = TYPES.get(kind, ('national', 'National parliament'))
    eid = f"fi-{'nat' if typ == 'national' else typ.lower()}-{date}"
    ename = f'Finland · {label} · {date[:4]}'
    # one municipality can appear once per party; add up just in case (e.g. joint lists split by district)
    agg = {}
    for code, name, party, v, look in rows:
        k = (code, party)
        if k in agg:
            agg[k][3] += v
        else:
            agg[k] = [code, name, party, v, look]
    os.makedirs(out, exist_ok=True)
    f = os.path.join(out, f'{eid}-municipal.csv.gz')
    with gzip.open(f, 'wt', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['election', 'election_name', 'date', 'type', 'country', 'level', 'code', 'name', 'party', 'europarty',
                    'votes', 'share', 'source', 'lookup'])
        for code, name, party, v, look in sorted(agg.values()):
            w.writerow([eid, ename, date, typ, 'FI', 'lau', code, name, party, '', v, '', SOURCE, look])
    print(f'{eid}: {len({a[0] for a in agg.values()})} municipalities, {len(agg)} rows -> {f}')


if __name__ == '__main__':
    main(*sys.argv[1:4])
