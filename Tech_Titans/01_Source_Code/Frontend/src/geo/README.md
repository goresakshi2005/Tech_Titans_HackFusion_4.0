# Taluka outlines

`talukas.json` holds the outline of each taluka named in `data/mock_grievance_history.csv`, as SVG paths.

- Source: geoBoundaries, gbOpen, India ADM3 (sub-districts), simplified geometry. Original data: Pathways Data
  Pvt. Ltd., lgdirectory.gov.in. https://www.geoboundaries.org/api/current/gbOpen/IND/ADM3/
- Licence: Open Data Commons Open Database License 1.0 (https://opendatacommons.org/licenses/odbl/1-0/). This file is
  an extract of that database and is offered under the same licence.
- Changes made: 16 boundaries kept, projected to a flat 600-unit-wide drawing, coordinates rounded to 0.1 unit,
  names spelled as in the CSV.
- Rebuild: download the simplified GeoJSON from the address above and run
  `python scripts/build_taluka_map.py <file>`.

The outlines are illustrative. They are not a legal or survey boundary.
