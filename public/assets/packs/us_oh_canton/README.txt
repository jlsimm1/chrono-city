Chrono-City Background Plate Drop-In Guide (us_oh_canton)
============================================================

engine.js automatically attempts to load each screen's bg_asset (960x430 WebP)
before falling back to the procedural SVG backdrop.

Act 1 plates:
  - bg_present_plaza.webp
  - bg_present_alley.webp
  - bg_past_hub.webp
  - bg_past_alley.webp

Act 2 plates:
  - bg_act2_zollinger_1907.webp
  - bg_act2_aultman_1907.webp
  - bg_act2_monument_1907.webp
  - bg_act2_monument_2026.webp
  - bg_act2_palace_1926.webp
  - bg_act2_hoover_2026.webp (optional — falls back to Victorian museum SVG until dropped in)

Act 3 plates (all optional — fall back to procedural SVG backdrops until dropped in):
  - bg_act3_hof_2026.webp
  - bg_act3_front_porch_1896.webp
  - bg_act3_dueber_1925.webp
  - bg_act3_mckinley_hotel_2026.webp
  - bg_act3_georges_1963.webp
  - bg_act3_georges_2026.webp
  - bg_act3_hof_1963.webp
  - bg_act3_future_2126.webp

Floor / Sidewalk Plane:
  - Keep the walkable floor/sidewalk horizon near y = 325..420 (within 960x430)
    so Sam (y = 330..365) and Layer 1 prop/character contact shadows align cleanly.
