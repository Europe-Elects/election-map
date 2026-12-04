#!/usr/bin/env bash
# Builds geo/lau/<CC>.json - one simplified TopoJSON file of municipalities (LAU) per country -
# from Eurostat GISCO's LAU boundaries. Runs in GitHub Actions (the result is cached there),
# because the source file is ~200 MB.
#   LAU_YEAR  LAU edition to use (default 2023)
#   SIMPLIFY  share of points kept (default 12%)
set -euo pipefail
YEAR="${LAU_YEAR:-2023}"
KEEP="${SIMPLIFY:-12%}"
SRC="https://gisco-services.ec.europa.eu/distribution/v2/lau/geojson/LAU_RG_01M_${YEAR}_3035.geojson"
WORK="$(mktemp -d)"
mkdir -p geo/lau

echo "Downloading LAU ${YEAR} boundaries"
curl -fsSL --retry 3 -o "$WORK/lau.geojson" "$SRC"

echo "Splitting by country"
python3 - "$WORK/lau.geojson" "$WORK" <<'EOF'
import json, sys
src, work = sys.argv[1], sys.argv[2]
d = json.load(open(src, encoding='utf-8'))
by = {}
for f in d['features']:
    p = f['properties']
    cc = p.get('CNTR_CODE')
    if not cc:
        continue
    f['properties'] = {'id': p.get('GISCO_ID') or f"{cc}_{p.get('LAU_ID')}", 'na': p.get('LAU_NAME') or p.get('LAU_ID')}
    by.setdefault(cc, []).append(f)
for cc, feats in by.items():
    json.dump({'type': 'FeatureCollection', 'features': feats}, open(f'{work}/{cc}.geojson', 'w', encoding='utf-8'))
    print(cc, len(feats))
EOF

for f in "$WORK"/??.geojson; do
  cc="$(basename "$f" .geojson)"
  npx --yes mapshaper@0.6 "$f" -rename-layers lau -simplify "$KEEP" keep-shapes -clean \
    -o "geo/lau/${cc}.json" format=topojson quantization=100000 force
done
rm -rf "$WORK"
ls -la geo/lau
