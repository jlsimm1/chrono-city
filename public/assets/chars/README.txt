Chrono-City Character Sprite Drop-In Guide
=========================================

engine.js automatically checks `public/assets/chars/sprites.json` to hot-swap
high-resolution transparent character sprites (`128x230` @2x WebP) onto Layer 1
and falls back cleanly to the cel-shaded Day-of-the-Tentacle SVG rigs when absent.

1. Shared Protagonist (`public/assets/chars/`):
   - sam_idle.webp
   - sam_talk.webp
   - sam_walk_1.webp
   - sam_walk_2.webp
   - sam_walk_3.webp
   - sam_walk_4.webp

2. Pack-Specific NPCs (`public/assets/packs/<pack_id>/chars/`):
   - <npc_id>_idle.webp
   - <npc_id>_talk.webp
   Examples (us_oh_canton):
   - tour_guide_idle.webp / tour_guide_talk.webp
   - ralph_hay_idle.webp / ralph_hay_talk.webp
   - jim_thorpe_idle.webp / jim_thorpe_talk.webp
   - george_halas_idle.webp / george_halas_talk.webp
   - act2_spangler_idle.webp / act2_spangler_talk.webp
   - act3_mckinley_1896_idle.webp / act3_mckinley_1896_talk.webp

3. Raw Art Pipeline (`raw_art/chars/`):
   Place single pose images (`sam_idle.png`) or horizontal/grid sheets
   (`sam_walk_sheet.png`) in `raw_art/chars/` (gitignored) and run:
     .venv\Scripts\python.exe pipeline/build_char_sprites.py
     .venv\Scripts\python.exe pipeline/build_char_sprites.py --pack-id us_oh_canton
   For sheets:
     .venv\Scripts\python.exe pipeline/build_char_sprites.py --grid 4x1 --prefix sam_walk
