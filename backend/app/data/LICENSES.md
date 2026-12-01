# Third-party data in this folder

`countries.json` is a derived database built by `scripts/build_countries.py` from:

- **mledoze/countries** (rev 5d15c0ff8c87) — https://github.com/mledoze/countries —
  licensed under the Open Database License (ODbL) 1.0. The derived `countries.json` is therefore also
  made available under ODbL 1.0. Attribution: "Country data © mledoze/countries contributors, ODbL".
- **davidmegginson/ourairports-data** (rev cfd8add57a26) — https://github.com/davidmegginson/ourairports-data —
  released into the public domain by OurAirports.

Editorial choices in the build script: Vatican City is labelled a UN observer (the source marks it a
member), and a reviewed list (`HUBS`, `NEAREST`) picks main international gateways where the capital
heuristic is wrong (e.g. Australia → SYD, Switzerland → ZRH, United States → IAD).
