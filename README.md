# lexa-parts

Personal KiCad component library: symbols, footprints and 3D models, with BOM-ready metadata.

## Layout
- `symbols/`    one `.kicad_sym` file per part category (e.g. `Lexa_Passives.kicad_sym`)
- `footprints/` `.pretty` folders of `.kicad_mod` files
- `3dmodels/`   `.step` models referenced by footprints
- `docs/`       conventions (see `docs/part-conventions.md`)

## Using it in KiCad
Clone the repo, then in KiCad set a path variable `LEXA_PARTS` (Preferences > Configure Paths) pointing at the clone. Register libraries with `${LEXA_PARTS}/...` paths so nothing is machine-specific.

Edit KiCad library files through KiCad or Konnect's library tools, not by hand.
