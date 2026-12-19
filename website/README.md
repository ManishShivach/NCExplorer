# NCExplorer website

The official website for [NCExplorer](https://github.com/ManishShivach/NCExplorer): a static
[Astro](https://astro.build) site, published with GitHub Pages at
`https://manishshivach.github.io/NCExplorer/`.

It lives entirely in this `website/` folder and never touches the desktop application. The one file it reads from
outside this folder is `../scripts/fix_ncexplorer_proj.sh`, which it publishes unchanged (see the FAQ section below).

## Requirements

- **Node.js 22.23.4 or newer** (Node 24 LTS recommended; see `.nvmrc`). Check with `node -v`.
  On macOS with Homebrew: `brew install node@24`, then follow Homebrew's note to put it on your `PATH`.
- npm (comes with Node).

## Run it locally

```bash
cd ~/Desktop/NCExplorer/website
npm ci            # first time only: installs exactly the versions in package-lock.json
npm run dev       # starts http://127.0.0.1:4321/
```

Keep that Terminal tab open while you browse. Stop the server with `Ctrl+C`
(or `npx astro dev stop` if it was started in the background).

The dev server listens on `127.0.0.1` only, so it is not visible to other devices on your network.
If port 4321 is busy, Astro picks the next free port and prints the address.

## Production build and preview

```bash
npm run build          # fetch release data → validate → build into dist/
npm run preview        # serve dist/ at http://127.0.0.1:4321/

npm run preview:pages  # build and serve exactly as GitHub Pages will:
                       # http://127.0.0.1:4321/NCExplorer/
```

`npm run build:offline` builds without contacting GitHub (uses the committed release data).
`npm run check` type-checks all pages and components.

## How downloads work

GitHub Releases is the main source of download information. The one exception is an installer shared
somewhere else, such as Google Drive, which is set by hand (see below).

1. `scripts/fetch-releases.mjs` reads `https://api.github.com/repos/ManishShivach/NCExplorer/releases`
   and writes `src/data/releases.json` (version, date, notes, files, sizes, URLs, SHA-256).
2. `scripts/validate-releases.mjs` checks it: every download URL must start with
   `https://github.com/ManishShivach/NCExplorer/releases/download/`, sizes must be positive,
   checksums must be 64 hex characters. Invalid data stops the build.
3. If GitHub is unreachable or rate-limited, the last validated `releases.json` is kept and the build
   continues (set `RELEASES_STRICT=1` to fail instead).

A platform with no installer, on GitHub or shared elsewhere, shows **Not yet available** with run-from-source steps.

### Installers shared outside GitHub Releases

`src/data/external-downloads.ts` lists installers shared elsewhere, by hand. Right now those are
the macOS `.dmg` and the Windows `NCExplorer.exe`, both on Google Drive. Each entry holds the share link,
file name, size, architecture, SHA-256, the date it was shared, who it works for, and whether it is an
installer or the app itself (`kind`), which decides the steps the download page shows. The comment at the top of the file says how each fact was read from the
file itself.

- An entry is used **only while the latest GitHub release has no installer for that platform.** Publish a
  macOS installer on GitHub Releases and the site offers that instead, with no code change
  (`src/lib/downloads.ts`).
- While an entry is in use, the download, home, security and privacy pages say where the file is hosted.
- Replacing the file on Drive changes its size and checksum: update the entry, or remove it if the link is
  no longer shared.

### Publishing installers so the site picks them up

Create a release on GitHub (Releases → *Draft a new release*), attach the installers, publish.
Name files so the platform and architecture can be read from the name, for example:

| Platform | Example file name |
| --- | --- |
| macOS, Apple silicon | `NCExplorer-1.0.0-macos-arm64.dmg` |
| macOS, Intel | `NCExplorer-1.0.0-macos-x86_64.dmg` |
| Windows | `NCExplorer-1.0.0-windows-x64-setup.exe` |
| Linux | `NCExplorer-1.0.0-linux-x86_64.AppImage`, `.deb`, `.rpm` |

Checksums: GitHub records a SHA-256 digest for every uploaded file, and the site uses it. You can also
attach `<file>.sha256` sidecars (which `build.py` already produces) or a `SHA256SUMS` file.

A file whose name has no architecture is shown as "Not stated in file name" rather than guessed. A file
that cannot be matched to a platform is listed under "Other files".

Installers must **not** be committed to the repository: GitHub rejects files over 100 MB, and the macOS
`.dmg` is about 387 MB. Releases accept files up to 2 GB each.

Publishing a release triggers a site rebuild automatically (see `../.github/workflows/pages.yml`).
Locally, run `npm run release-data` (or `npm run build`) to refresh.

### Previewing the "installer available" design

```bash
npm run dev:preview-releases
```

This loads `src/data/releases.preview.json` — clearly fake data (URLs on the reserved `.invalid` domain,
a red "Preview release data" banner on every page). It works only with `astro dev`; `astro build`
refuses to run while `NCE_PREVIEW_RELEASES=1` is set.

## FAQ and the macOS repair script

The FAQ lives at `/faq/` (`src/pages/faq.astro`). Its "macOS installation & troubleshooting" category explains the
pyproj / Rasterio PROJ conflict and offers `fix_ncexplorer_proj.sh` for download.

- **One copy of the script.** The download is generated at build time from `../scripts/fix_ncexplorer_proj.sh`
  (the repository's `scripts/` folder) by `src/pages/downloads/[name].sh.ts`, served at
  `/downloads/fix_ncexplorer_proj.sh`. Size, line count, SHA-256 and the inline listing come from the same file
  (`src/lib/repair-script.ts`). Do not copy the script into `public/`.
- If the file is missing, the FAQ shows "Download unavailable" and no link. If it contains Windows (CR) line
  endings, the build fails on purpose.
- **Status is set by hand** in `src/data/macos-proj.ts`, and only from evidence:
  `fixedReleaseVersion` once a published release has been checked on a Mac (starts, projections, GeoTIFF and
  shapefile layers work); `scriptConfirmedOnMac` once a repaired app has been checked the same way; `reviewed`
  each time you review it. A published release is never assumed to be fixed.

## Project structure

```
website/
  astro.config.mjs      site + base (DEPLOY_TARGET=pages → /NCExplorer/), CSP, sitemap
  public/               favicon, app icons, social card image
  scripts/              release metadata fetch + validation
  src/
    assets/brand/       logo (cropped from assest/NCE_logo_with_name.png) and icon
    assets/screenshots/ app screenshots (from assest/; see note below)
    assets/categories/  the app's own 17 operator-category icons
    components/         Header, Footer, Screenshot, Lightbox, FeatureRow, AssetItem, …
    data/               site facts, screenshots, platforms, categories, release data, macOS PROJ status
    layouts/Base.astro  page shell: SEO, Open Graph, JSON-LD, skip link
    lib/                base-aware URLs, release helpers, repair-script loader
    pages/              one file per page; downloads/[name].sh.ts serves the repair script
    styles/global.css   design tokens and base styles
```

**Screenshots.** The website copy of the main-window screenshot has the File Explorer's home-folder
path and folder names blurred for privacy. The originals in `assest/` are untouched. To replace a
screenshot, put the new PNG in `src/assets/screenshots/` with the same name and update its caption and
alt text in `src/data/screenshots.ts`.

**Facts.** Figures such as "943 operators" live in `src/data/site.ts` with a comment saying where each
comes from in the repository. Update them there when the app changes.

## Security and privacy

- No cookies, analytics, third-party scripts, fonts or images. Fonts are self-hosted.
- Content-Security-Policy is generated by Astro (`security.csp`) as a `<meta>` tag with hashes for every
  script and style. GitHub Pages cannot send custom HTTP headers, so `frame-ancestors`,
  `X-Frame-Options` and `X-Content-Type-Options` are not available (explained on `/security/`).
- Release notes from GitHub are rendered as plain text, never as HTML.
- No token is ever used in browser code. In GitHub Actions the built-in `GITHUB_TOKEN` is used only by
  the build step, to raise the API rate limit.
- **To do on GitHub:** enable *Settings → Code security → Private vulnerability reporting*, so the
  "Report a vulnerability" flow described on `/security/` works.

## How it is deployed

The site is live at `https://manishshivach.github.io/NCExplorer/`, built and published by
`../.github/workflows/pages.yml` — at the repository root, not in this folder.

- **Pages source:** *GitHub Actions* (`build_type: workflow`), with HTTPS enforced.
- **The workflow runs on** a push to `main` that touches `website/**` or
  `scripts/fix_ncexplorer_proj.sh`; a release published, edited or deleted; a weekly cron
  (Mondays, as a safety refresh of release data); and *Run workflow* in the Actions tab.
- **It builds** with `npm run build:pages` (`DEPLOY_TARGET=pages`, base path `/NCExplorer/`)
  on Node 24, then deploys with `actions/deploy-pages`.

Release data is refreshed on every run, so publishing a release updates the download page
with no code change. To deploy by hand: `gh workflow run pages.yml`.

Never commit `node_modules/`, `dist/` or `.astro/` — see `.gitignore`.
