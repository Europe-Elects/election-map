#!/usr/bin/env bash
# Turns a country's electoral-district boundaries (any GeoJSON / Shapefile in any projection) into
# geo/district/<CC>.json, the form the map draws. Each district needs an id that matches the results' `code`
# column, and a name. Example for Slovenia (88 volilni okraji, GURS Register of Spatial Units, CC BY 4.0,
# via https://github.com/stefanb/gurs-rpe data/VDV/VDV_VO.geojson):
#
#   bash convert/district_boundaries.sh SI VDV_VO.geojson 'id="SI_VO"+VDV_ID, na=VDV_UIME.replace("Volilni okraj ","")'
set -euo pipefail
CC="$1"; SRC="$2"; EXPR="$3"
mkdir -p geo/district
npx --yes mapshaper@0.6 "$SRC" -each "$EXPR" -filter-fields id,na -rename-layers district -proj EPSG:3035 \
  -simplify 8% keep-shapes -clean -o "geo/district/${CC}.json" format=topojson quantization=100000 force
