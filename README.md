# European Election Map

A zoomable map of election results across Europe. You choose:
- the election: EP, national, regional or local;
- the level: country, NUTS 1, NUTS 2, NUTS 3 or municipality;
- the Europarty. The default view colours each area by its strongest Europarty. Picking a Europarty shades each area by that Europarty's vote share instead.

Clicking an area zooms in on it and shows its full results by Europarty and by party.

## How it works

| Path | What it is |
|---|---|
| `raw/*.csv` | **Results go here**, one or more CSV files in the format below |
| `scripts/build_data.py` | Turns `raw/` into `data/elections.json` and `data/results/<election>.json` |
| `geo/nuts/0–3.json` | NUTS 2024 boundaries (Eurostat GISCO, 1:3M, European LAEA projection), committed |
| `scripts/build_lau.sh` | Builds `geo/lau/<CC>.json`, the municipalities per country, from GISCO LAU. Runs in Actions and is cached there |
| `index.html` | The map |
| `.github/workflows/build.yml` | Builds everything and publishes it on GitHub Pages on every push |

**Setup (once):** go to Settings → Pages → Source and choose **GitHub Actions**. The first build downloads the municipal boundaries, which takes a few minutes. Later builds take under a minute.

## Results format

Each row is one party in one area. The columns can come in any order. The files can be comma-, semicolon- or tab-separated, in UTF-8.

| Column | Required | Example | Notes |
|---|---|---|---|
| `election` | yes | `ep2024` | A short id. One map entry per id |
| `election_name` | yes | `European Parliament 2024` | Shown in the menu |
| `date` | yes | `2024-06-09` | YYYY-MM-DD. The newest election opens first |
| `type` | yes | `EP` | `EP`, `national`, `regional` or `local` |
| `country` | yes | `DE` | ISO-2 code, as used by Eurostat (Greece = `EL`) |
| `level` | yes | `3` | `0` = country, `1`/`2`/`3` = NUTS, `lau` = municipality |
| `code` | yes | `DE212` | The NUTS 2024 code, or the GISCO LAU id for municipalities (`DE_09162000`). For countries outside NUTS, like the UK, Ukraine or Moldova, use the ISO-2 code (country level only) |
| `name` | | `München` | If left empty, the boundary file's name is used |
| `party` | yes | `CSU` | |
| `europarty` | | `EPP` | `PES`, `EPP`, `ALDE`, `EDP`, `EGP`, `EFA`, `PEL`, `ELA`, `ECR`, `Patriots.eu`, `ESN`, `Volt`, `PPEU`, `ECPP`, `ECL` or `Animal Politics EU`. Leave it empty for parties with no Europarty. EP group names (S&D, Renew, PfE …) are converted automatically |
| `votes` | one of the two | `250000` | |
| `share` | one of the two | `30.4` | In %. If only votes are given, the shares are worked out |
| `nuts3` | | `DE212` | Municipal rows only: the NUTS 3 region, so municipal votes can be added up into NUTS 3 and above |

**Adding up:** when results come with votes, the coarser levels that weren't supplied are filled in automatically: NUTS 3 → NUTS 2 → NUTS 1 → country. Municipal results are added into NUTS 3 the same way when `nuts3` is filled in. Shares can't be added up, so results that have only shares appear at the levels supplied and nowhere else.

**Party results:** a party's Europarty share in an area is the sum of the shares of all its parties there.

See `raw/TEMPLATE.csv.example`.

## Embedding in WordPress

Paste this into a Custom HTML block. The page reports its height, so the frame always fits.

```html
<iframe id="ee-map" src="https://europe-elects.github.io/<repo-name>/" title="European election map"
        style="width:100%;height:900px;border:0;display:block" loading="lazy"></iframe>
<script>
window.addEventListener('message', function (e) {
  var f = document.getElementById('ee-map');
  if (!f || e.origin !== 'https://europe-elects.github.io' || e.source !== f.contentWindow) return;
  if (e.data && e.data.height) f.style.height = Math.ceil(e.data.height) + 'px';
});
</script>
```

You can open the map at a particular view by adding these to the address: `?election=ep2024&level=2&party=EPP`.
