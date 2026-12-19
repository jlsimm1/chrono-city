# Chrono-City

**A point-and-click time-travel adventure set in real cities, with a pipeline that builds a new city from open data.**

![Centennial Plaza, Canton, Ohio, in the present day](public/assets/packs/us_oh_canton/bg_present_plaza.webp)

> In development. Built by Jeff Simmons with a team of AI agents in Google Antigravity. The preview site is not public yet.

## The game

Something has gone wrong with time in Canton, Ohio. You walk the city across more than two centuries, talk to the people there, pick up and combine objects, and put history back on track.

- **A three-act campaign in Canton, Ohio,** that moves between 1896, the early 1900s, 1963, the present day and a future Canton in 2126.
- **Illustrated scenes:** 18 background plates for Canton, animated characters with walk cycles, idle breathing, blinks and lip-sync, and props that change on screen when you fix them.
- **Classic verbs, modern play:** Look, Talk, Pick Up, Use, Open, Give and Combine, a map, a history log, a hotspot magnifier, full keyboard play, and a stage that scales from a phone to a large desktop.
- **Real history in every scene.** Each city's places, people and dates come from public sources, and history cards tell the player what really happened there.

| 1896 | 2126 |
| --- | --- |
| ![A Victorian front porch in 1896](public/assets/packs/us_oh_canton/bg_act3_front_porch_1896.webp) | ![A future Canton skyline in 2126](public/assets/packs/us_oh_canton/bg_act3_future_2126.webp) |

## Any city, built from open data

The game engine knows nothing about Canton. Every city is a JSON pack that follows a published schema, and the engine loads whichever pack the player picks. Seven packs are playable now: Canton, Akron, Cleveland, Columbus, Marietta and North Canton in Ohio, and Pittsburgh in Pennsylvania.

A Python pipeline builds a new city in stages:

1. **Gather** a city dossier from Wikidata, Wikipedia and OpenStreetMap, keeping out places that belong to neighbouring towns.
2. **Compile** the dossier into scenes, items and a puzzle graph.
3. **Add humour** with a comedy pass that may not change any fact.
4. **Fetch art** that is openly licensed on Wikimedia.
5. **Prove it can be finished:** a solver walks the puzzle graph and the build fails if any city cannot be completed.

A new city can be generated from GitHub's Actions tab with a city and state name.

## How it is tested

- 39 Python unit tests cover the city pipeline, the character sprites and beta readiness.
- On every push, GitHub Actions checks each city pack against the schema and proves it can be finished, and deploys only if every pack passes.

## Built with

JavaScript, HTML and CSS (no framework) for the game. Python for the city pipeline. JSON Schema for the city packs. GitHub Actions for tests and deploys.

## Run it locally

```bash
cd public
python3 -m http.server 8000
```

Then open http://localhost:8000. Add `?pack=us_pa_pittsburgh` (or any pack name in `public/packs/manifest.json`) to load another city.

To build a city pack yourself:

```bash
pip install -r pipeline/requirements.txt
python pipeline/build_city.py --city Toledo --state OH
python pipeline/validate_packs.py
```

## About

Chrono-City is one of several products I build with AI agents. More about me and my work: [github.com/jlsimm1](https://github.com/jlsimm1).
