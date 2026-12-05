# European Election Map

A zoomable map of election results across Europe. You choose:
- the election: EP, national, regional or local;
- the level: country, NUTS 1, NUTS 2, NUTS 3, electoral district (where a country's results come by district) or municipality;
- the Europarty. The default view colours each area by its strongest Europarty. Picking a Europarty shades each area by that Europarty's vote share instead.

Clicking an area zooms in on it and shows its full results by Europarty and by party.

## Using the map

The reader chooses an **election type**, a **year** (slider) and a **level**. The map always shows the whole of Europe: each country shows its most recent election of that type held up to the end of the chosen year (regional and local elections: each region's or council's most recent one). Moving the slider shows how the map changes over time. Hovering an area shows which election it comes from. Links can set the view with `?type=national&year=1975&level=reg` (and `by=ideology`, `lead=party`, `party=EPP`).

In the **Regional** level, a country without regional results for that election is shown as a whole.

## How it works

| Path | What it is |
|---|---|
| `raw/*.csv` | **Results go here**, one or more CSV files in the format below |
| `scripts/build_data.py` | Turns `raw/` into `data/elections.json` and `data/results/<election>.json` |
| `geo/nuts/0–3.json` | NUTS 2024 boundaries (Eurostat GISCO, 1:3M, European LAEA projection), committed |
| `geo/nuts/uk1–3.json` | UK regions from the NUTS 2016 edition (the UK left NUTS in 2021), same source and projection |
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
| `level` | yes | `3` | `0` = country, `1`/`2`/`3` = NUTS, `district` = electoral district (needs `geo/district/<CC>.json`), `lau` = municipality |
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

## Results included

| Elections | Source | Shown down to |
|---|---|---|
| European Parliament 2019 and 2024, EU27 | BLUE_EP (F. Hublet, 2024, CC BY 4.0) | Municipality |
| Norway Storting 2025 | Valgdirektoratet | Municipality |
| Romania Senate 2024 | Permanent Electoral Authority | Municipality |
| Hungary National Assembly 2022 (list votes) | National Election Office | Municipality (Budapest as one) |
| Slovenia National Assembly 2026 | State Election Commission | Electoral district (88 volilni okraji) |
| Liechtenstein Landtag 2025 | | Municipality |
| Bundestag 2025, Rhineland-Palatinate only (second votes) | | Municipality |
| Montenegro Parliament 1992–2023, presidential 1990–2023 | | Municipality |
| Regional: Rhineland-Palatinate 2026, Burgenland 2026, Vienna 2025, Madeira 2024 and 2025, Danish regions 2025, Finnish counties 2025, Croatian county assemblies 2025 | | Municipality |
| Local: French municipal 2026 (round 1), Croatian councils 2025, Vienna district councils 2025 | | Municipality |
| National parliaments 1983–2025, 30 countries; European Parliament 1987–2014 | EU-NED (Schraff, Vergioglou & Demirci 2022, *Party Politics*; NUTS 2024 edition by Demirci & Schraff) | NUTS 3 (NUTS 2 in Ireland, the UK and parts of Greece and Spain; Slovenia national) |
| UK general elections 2010–2024 | UK Parliament election results (House of Commons Library, Open Parliament Licence), via github.com/ukparliament/psephology-datasette | UK regions (NUTS 1) |
| National parliaments 1945 onwards where EU-NED has none | CLEA Lower Chamber Elections Archive (Kollman, Hicken, Caramani, Backer, Lublin, Selway & Gibson), release 2025-10-15 | Region where constituencies match NUTS regions (AT, BG, CH, DE, ES, FR, IT, NO, RO, SE, SK, AL; approximately BE, DK, FI, EL, IE, PT), otherwise country |
| Remaining national elections, and European Parliament 1979–1989 | ParlGov (Döring, Huber & Manow, CC0) | Country |

Notes:
- **Historic elections** (`raw/historic/`, written by `convert/historic.py`):
  - Exact dates come from ParlGov. Where it has none (e.g. Western Balkans, Ukraine, Moldova, Greece before 1974, Turkey before 1983), the election is dated by month only.
  - French elections show first-round votes and the first-round date.
  - Germany before 1990: West Germany, second (list) votes. In mixed systems (DE, HU, LT, HR, AL, Italy 1994–2001) only the list tier is used.
  - CLEA constituencies are put on the regional map only when the matched constituencies hold at least 97% of an election's votes; otherwise the election is shown at country level. Each CLEA result was checked against ParlGov's national result; five that were more than 2 points off for the largest party use ParlGov instead.
  - Party names come from Party Facts (Döring & Regel) where the datasets link to it.
  - **UK:** 1992–2005 from EU-NED (NUTS 2), 2010–2024 from Parliament's database (EU-NED's 2019 file has Labour's and the Liberal Democrats' votes swapped), 1945–1987 from CLEA, with each constituency placed in its region by the place names in its name (approximate).
  - **Approximate regions** for Belgium, Denmark, Finland, Greece, Ireland and Portugal before EU-NED starts: their old constituencies don't follow today's NUTS borders, so each is counted in the region that holds most of its voters (Brussels-Halle-Vilvoorde as Brussels, Vejle and Viborg amter as Syddanmark and Midtjylland, Vaasa as Länsi-Suomi, Lisbon and Setúbal districts as Grande Lisboa and Península de Setúbal, Irish constituencies by their first county). The source line on the map says so.
  - **Ideology fallback:** where the mastersheet has no ideology for a party (mostly parties that no longer exist), its ParlGov party family is used: social democrats → Centre-left, liberals → Liberalism, Christian democrats and conservatives → Centre-right, greens → Green politics, agrarians → Agrarianism, communists/socialists → Left-wing (Far-left if ParlGov's left-right score is 1.3 or below), radical right → Right-wing (Far-right at 8.8 or above). Special-issue parties stay blank. Edit `FAMILY_IDEOLOGY` in `convert/historic.py` to change this. The mastersheet always wins.
  - For elections before 1990, a party is only linked to the mastersheet by abbreviation if the sheet's party also shares two words with its full name (abbreviations get reused: PCI 1948 ≠ Progetto Civico Italia). No Europarty is given for elections before that Europarty was founded, unless the mastersheet has a start date.
- Vienna is a single municipality on the map, so it appears as one area.
- In Rhineland-Palatinate, postal votes counted for a whole Verbandsgemeinde can't be assigned to a single municipality. They count towards the district (NUTS 3) and above, but the municipal shares are based on ballot-box votes.
- French municipal lists carry "nuances" (LDVD, LUG …), not parties. Only the party nuances (LRN, LLR, LSOC …) are linked to a Europarty.

## Electoral districts

Some countries report results by electoral district, not by municipality. For these, the map has a **District** level, drawn from `geo/district/<CC>.json`.
- **Slovenia:** the 88 volilni okraji, from GURS's Register of Spatial Units (CC BY 4.0).
- **Other countries:** to add Irish or Italian constituencies, for example, run `convert/district_boundaries.sh` on the boundary file. Then write the results with `level` = `district`, the district ids as `code`, and each district's NUTS 3 region in `nuts3`, so they add up to NUTS 3 and above.

## Converting results

`convert/` holds the scripts that turned the source files into `raw/`:
- `convert/blue_ep.py` converts the EP data.
- `convert/elections.py` converts the single files, with one function per file.
- `convert/historic.py` converts EU-NED, CLEA and ParlGov (see its header for the inputs).

**Europarties come straight from the Europe Elects party mastersheet, on every build.** The build downloads the sheet and gives each party the Europarty valid in that election's year. A party is matched in one of two ways:
- **By Entity ID**, where `party_ids.csv` links the party to one. Add a line there (`country,party,entity_id`) whenever a party name in the results doesn't match the sheet, e.g. `FI,KESK,FI201471`.
- **By name**, from the abbreviations and names the converters recorded in each row's `lookup` column.

Parties the sheet doesn't know keep the Europarty stored in `raw/`. The build log lists every Europarty the sheet changed.

**Setup:** add a repository secret named `MASTERSHEET_ID` (Settings → Secrets and variables → Actions) containing the id in the sheet's address: `…/spreadsheets/d/<this part>/edit`. The sheet must be viewable by anyone with the link. A change to the sheet shows on the map at the next build; run "Build election map" from Actions to update straight away.

The converters can also be rerun locally with a sheet export saved as `convert/parties.tsv`, or pointed to by `MASTERSHEET=<file>`.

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
