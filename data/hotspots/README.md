# Hotspot lists

Each file here is a hotspot CSV in the import format (`docs/BUILD_PROMPT.md` §5.2 item 11):

```
id, name, type, lat, lon, police_station, zone, source
```

Import one with:

```
python tools/import_hotspots.py data/hotspots/hyderabad-waterlogging-areas.csv
```

The same file can be imported again later. Existing ids are updated, new ids are added, and nothing is deleted.

## `hyderabad-waterlogging-areas.csv` (29 areas, compiled 30 Nov 2026)

These are interim areas until HYDRAA or GHMC provide their point-level list (QUESTIONS.md Q33). Every row's `source` column cites where the name comes from and how the position was found.

### Names

Each name is taken exactly as written in one of these two sources.

- **Telangana Today, 8 Aug 2026**, "Heavy monsoon rains: nearly 1,000 waterlogging hotspots trouble Hyderabad commuters":
  - **CMC:** six stretches. Two of them, IIIT Junction and Biodiversity, are not in this file (see below).
  - **MMC:** six stretches.
  - Each row quotes the sentence that names the stretch.
- **GHMC's 2019 list of 123 waterlogging points**, as reported by The News Minute, 25 Jun 2019:
  - The article's text names the areas the points are in. The point-level list itself is published only as images, so it is not used here.
  - Six areas appear in both sources, and their rows cite both.

### Positions

Positions come from the OpenStreetMap Nominatim geocoder (© OpenStreetMap contributors, ODbL). They are **approximate**:
- **Most rows:** the centre of the suburb or neighbourhood of that name.
- **Mirchowk and Mahankali:** the police station of that name, since OpenStreetMap has no locality by those names.
- **Marredpally and Kacheguda:** the centre of the mandal or ward boundary of that name.

None of these is the exact spot that floods. The UI says so ("marked at the area centre").

### Left out

Three names had no reliable OpenStreetMap match, so they are not in the file rather than placed by guesswork:
- IIIT Junction
- Biodiversity
- Gopalpuram

### What this list is not

- It is not a ranking: there are no severity grades, because none of the sources gives them per place.
- It is not complete: the sources count 500 or more points in GHMC alone.
