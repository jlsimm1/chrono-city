# Chrono-City — Point & Click Time-Travel Adventure Starter

A modular, data-driven *Day of the Tentacle*-inspired point-and-click adventure engine that launches with **Canton, Ohio (Act 1: Kickoff at Auto Row)** and dynamically loads interchangeable City Pack JSON files.

## Folder Structure

```text
chrono-city-starter/
├── public/                        # Static web root (deployed to SetraHost cPanel or GitHub Pages)
│   ├── index.html                 # Game UI shell
│   ├── styles.css                 # Retro SCUMM-style theme
│   ├── engine.js                  # 100% data-driven game engine (fetches JSON packs dynamically)
│   └── packs/
│       ├── manifest.json          # Lists available city packs for the in-game switcher
│       ├── schema-v1.json         # Formal JSON Schema for all city packs
│       ├── us_oh_canton.json      # Hand-crafted Canton, Ohio Act 1 pack (default)
│       └── us_oh_akron.json       # Demo second city pack (Akron, Ohio) to test live city swapping
├── pipeline/                      # Off-server Python tooling (never uploaded to public_html)
│   ├── generate_city.py           # Queries OpenStreetMap, Wikidata & Overpass to build new city packs
│   ├── validate_packs.py          # Validates all packs against schema-v1.json
│   └── requirements.txt
├── .github/workflows/
│   ├── deploy.yml                 # Auto-deploys ./public/ to SetraHost cPanel via FTP on every push
│   └── generate-city.yml          # Manual GitHub Action to generate a new city pack from GitHub UI
├── .cpanel.yml                    # Optional config if using cPanel's built-in Git Version Control
└── README.md
```

---

## 1. Run Locally (30 Seconds)

Because modern browsers block `fetch()` calls on local `file://` paths, start a tiny local web server from inside `public/`:

```bash
cd public
python3 -m http.server 8000
```

Then open **http://localhost:8000** in your browser.
*(Tip: You can also open a specific pack directly via URL, e.g., `http://localhost:8000/?pack=us_oh_akron`, or click **Load JSON Pack** in the top bar to test any local `.json` file.)*

---

## 2. Upload to GitHub

1. Create a new repository on GitHub (e.g., `chrono-city`).
2. Unzip this starter folder and push it up:
   ```bash
   cd chrono-city-starter
   git init
   git add .
   git commit -m "Initial Chrono-City starter with Canton Act 1 dynamic JSON engine"
   git branch -M main
   git remote add origin https://github.com/YOUR_USERNAME/chrono-city.git
   git push -u origin main
   ```

---

## 3. Auto-Deploy to SetraHost (cPanel)

### Option A: Automated FTP Deploy via GitHub Actions (Recommended)
1. In your SetraHost **cPanel**, open **FTP Accounts** and create a dedicated FTP user pointing to `/public_html` (or your subdomain directory).
2. In your GitHub repo, go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `FTP_SERVER` (e.g., `ftp.yourdomain.com`)
   - `FTP_USERNAME` (e.g., `deploy@yourdomain.com`)
   - `FTP_PASSWORD`
3. Every push to `main` now validates your JSON packs and automatically syncs `public/` live to SetraHost.

### Option B: GitHub Pages (Instant Free Preview)
In GitHub **Settings → Pages**, deploy from a GitHub Action or point a domain directly to your `public/` files.

---

## 4. Generate a New City Pack

Run the generator locally:

```bash
pip install -r pipeline/requirements.txt
python pipeline/generate_city.py --city "Pittsburgh" --state "Pennsylvania" --tree "Eastern Hemlock"
python pipeline/validate_packs.py
```

Or run it directly from GitHub's **Actions → Generate New City Pack → Run workflow** tab!
