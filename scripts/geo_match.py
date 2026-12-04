"""Helpers for build_data.py: find municipalities (LAU) by code or by name, and work out which
NUTS 3 region each one lies in, from the boundary files in geo/.

Results files often come with national municipality codes (INSEE, AGS, SIRUTA, kommunenummer …) or
only with names. Eurostat's LAU ids are "<CC>_<national code>", so a code is tried as given, then
with the country prefix, then with leading zeros; failing that, the municipality name is matched.
"""
import json
import os
import re
import unicodedata

try:
    from shapely.geometry import shape, Point
    from shapely.strtree import STRtree
except ImportError:          # without shapely, municipalities can't be placed in NUTS 3 automatically
    shape = None


def norm(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r"\b(kommune|kommun|gemeinde|stadt|markt|municipality|municipio|comune|commune|opcina|opstina|obcina|grad|"
               r"kunta|kaupunki|stad|miasto|gmina|ville|city|town|municipiul|oras|comuna|dimos|de|di|la|le|les|el)\b", ' ', s)
    return re.sub(r'[^a-z0-9]+', '', s)


def topo_features(topo, obj):
    """Minimal TopoJSON -> GeoJSON-like geometries (enough for polygons)."""
    tr = topo.get('transform')
    arcs = []
    for arc in topo['arcs']:
        x = y = 0
        pts = []
        for p in arc:
            if tr:
                x += p[0]; y += p[1]
                pts.append([x * tr['scale'][0] + tr['translate'][0], y * tr['scale'][1] + tr['translate'][1]])
            else:
                pts.append(p)
        arcs.append(pts)

    def ring(ids):
        out = []
        for i in ids:
            a = arcs[i] if i >= 0 else arcs[~i][::-1]
            out.extend(a if not out else a[1:])
        return out

    feats = []
    for g in topo['objects'][obj]['geometries']:
        t = g.get('type')
        if t == 'Polygon':
            geom = {'type': 'Polygon', 'coordinates': [ring(r) for r in g['arcs']]}
        elif t == 'MultiPolygon':
            geom = {'type': 'MultiPolygon', 'coordinates': [[ring(r) for r in p] for p in g['arcs']]}
        else:
            continue
        feats.append((g.get('properties') or {}, geom))
    return feats


class Geo:
    def __init__(self, geo_dir='geo'):
        self.dir = geo_dir
        self._lau = {}
        self._nuts3 = None

    def lau(self, cc):
        """{id: {'na': name, 'pt': representative point or None}} for one country, plus a name index."""
        if cc not in self._lau:
            f = os.path.join(self.dir, 'lau', f'{cc}.json')
            ids, names = {}, {}
            if os.path.exists(f):
                topo = json.load(open(f, encoding='utf-8'))
                obj = 'lau' if 'lau' in topo['objects'] else next(iter(topo['objects']))
                for props, geom in topo_features(topo, obj):
                    pt = None
                    if shape:
                        try:
                            pt = shape(geom).representative_point()
                        except Exception:
                            pt = None
                    ids[props['id']] = {'na': props.get('na', ''), 'pt': pt}
                    names.setdefault(norm(props.get('na')), []).append(props['id'])
            self._lau[cc] = (ids, names)
        return self._lau[cc]

    def has_lau(self, cc):
        return bool(self.lau(cc)[0])

    def find(self, cc, code, name, nuts3=None):
        """Eurostat LAU id for a municipality given its national code and/or name, or None. Where a name
        exists more than once in the country, the NUTS 3 region (if given) decides."""
        ids, names = self.lau(cc)
        if not ids:
            return None
        code = str(code or '').strip()
        if code:
            raw = code[3:] if code[:3].upper() == f'{cc}_' else code
            cands = [code, f'{cc}_{raw}', f'{cc}_{raw.lstrip("0")}']
            cands += [f'{cc}_{raw.zfill(n)}' for n in range(len(raw) + 1, 13)]
            for c in cands:
                if c in ids:
                    return c
        if name:
            hit = names.get(norm(name))
            if hit and len(hit) == 1:
                return hit[0]
            if hit and nuts3:
                same = [h for h in hit if (self.nuts3_of(cc, h) or '')[:len(nuts3)] == nuts3[:5]]
                if len(same) == 1:
                    return same[0]
        return None

    def name(self, cc, lau_id):
        return self.lau(cc)[0].get(lau_id, {}).get('na')

    def nuts3_of(self, cc, lau_id):
        if not shape:
            return None
        if self._nuts3 is None:
            f = os.path.join(self.dir, 'nuts', '3.json')
            topo = json.load(open(f, encoding='utf-8'))
            polys, codes = [], []
            for props, geom in topo_features(topo, 'nutsrg'):
                polys.append(shape(geom).buffer(0)); codes.append(props['id'])
            self._nuts3 = (STRtree(polys), polys, codes)
        tree, polys, codes = self._nuts3
        pt = self.lau(cc)[0].get(lau_id, {}).get('pt')
        if pt is None:
            return None
        best = None
        for i in tree.query(pt):
            if not codes[i].startswith(cc[:2]) and not (cc == 'EL' and codes[i].startswith('EL')):
                continue
            if polys[i].contains(pt):
                return codes[i]
            d = polys[i].distance(pt)
            if best is None or d < best[0]:
                best = (d, codes[i])
        if best is None:      # coarse NUTS 3 outlines can miss small coastal municipalities: take the nearest
            near = sorted((polys[i].distance(pt), codes[i]) for i in range(len(codes)) if codes[i][:2] == cc[:2])
            best = near[0] if near else None
        return best[1] if best else None
