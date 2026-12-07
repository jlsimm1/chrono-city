Sprint 2C Background Plate Drop-In Guide (us_oh_canton)
======================================================

engine.js automatically attempts to load a 960x430 WebP background plate
for each screen before falling back to the procedural SVG backdrop.

Place transparent/opaque 960x430 .webp files in this directory using these
exact filenames:

  - bg_present_plaza.webp
  - bg_present_alley.webp
  - bg_past_hub.webp
  - bg_past_alley.webp

Floor / Sidewalk Plane:
  - Keep the walkable floor/sidewalk horizon near y = 325..420 (within 960x430)
    so Sam (y = 330..365) and Layer 1 prop/character contact shadows align cleanly.
