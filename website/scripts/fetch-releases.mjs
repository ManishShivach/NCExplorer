#!/usr/bin/env node
// Fetch NCExplorer's published GitHub Releases and write src/data/releases.json.
//
// Runs before every build. It never makes data up:
//   * zero releases is a valid result ("not yet available" on the site);
//   * on any failure (network, rate limit, invalid data) it keeps the last
//     validated releases.json untouched and exits 0 with a warning, so a GitHub
//     outage cannot take the website down or publish partial data.
//   * set RELEASES_STRICT=1 to make failures fatal instead.
//
// Optional: GITHUB_TOKEN (server-side only, e.g. the built-in Actions token)
// raises the API rate limit. It is never written to the output.

import { readFile, writeFile, rename } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import {
  REPO, RELEASES_PAGE, SCHEMA_VERSION, classifyAsset, isChecksumFile, parseChecksumText, validateReleases,
} from './release-lib.mjs';

const OUT = fileURLToPath(new URL('../src/data/releases.json', import.meta.url));
const STRICT = process.env.RELEASES_STRICT === '1';
const API = `https://api.github.com/repos/${REPO}/releases?per_page=100`;

function headers(extra = {}) {
  const h = {
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'ncexplorer-website-build',
    ...extra,
  };
  if (process.env.GITHUB_TOKEN) h.Authorization = `Bearer ${process.env.GITHUB_TOKEN}`;
  return h;
}

async function getText(url) {
  const res = await fetch(url, { headers: { 'User-Agent': 'ncexplorer-website-build' }, signal: AbortSignal.timeout(20000) });
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  return res.text();
}

async function checksumFor(asset, allAssets) {
  // 1. GitHub's own digest for the uploaded file.
  if (typeof asset.digest === 'string' && asset.digest.startsWith('sha256:')) {
    const hex = asset.digest.slice(7).toLowerCase();
    if (/^[a-f0-9]{64}$/.test(hex)) return { sha256: hex, sha256Source: 'github-digest' };
  }
  // 2. A sidecar published next to it, e.g. NCExplorer-1.0.0-macos.dmg.sha256
  const sidecar = allAssets.find((a) => a.name === `${asset.name}.sha256` || a.name === `${asset.name}.sha256sum`);
  // 3. A SHA256SUMS file covering the whole release.
  const sums = allAssets.find((a) => /^(sha256sums(\.txt)?|checksums\.txt)$/i.test(a.name));
  for (const [file, source] of [[sidecar, 'sidecar'], [sums, 'sums-file']]) {
    if (!file) continue;
    try {
      const hex = parseChecksumText(await getText(file.browser_download_url), asset.name);
      if (hex) return { sha256: hex, sha256Source: source };
    } catch (e) {
      console.warn(`  ! could not read ${file.name}: ${e.message}`);
    }
  }
  return { sha256: null, sha256Source: null };
}

async function main() {
  console.log(`Fetching releases for ${REPO} …`);
  const res = await fetch(API, { headers: headers(), signal: AbortSignal.timeout(20000) });
  if (res.status === 403 || res.status === 429) {
    throw new Error(`GitHub API rate limit or access refused (HTTP ${res.status}; remaining=${res.headers.get('x-ratelimit-remaining')})`);
  }
  if (!res.ok) throw new Error(`GitHub API returned HTTP ${res.status}`);
  const raw = await res.json();
  if (!Array.isArray(raw)) throw new Error('GitHub API response is not a list');

  const releases = [];
  for (const r of raw) {
    if (r.draft) continue; // never show unpublished drafts
    const software = (r.assets ?? []).filter((a) => a.state === 'uploaded' && !isChecksumFile(a.name));
    const assets = [];
    for (const a of software) {
      const { platform, arch, format } = classifyAsset(a.name);
      assets.push({
        name: a.name,
        platform,
        arch,
        format,
        size: a.size,
        url: a.browser_download_url,
        updatedAt: a.updated_at,
        ...(await checksumFor(a, r.assets)),
      });
    }
    releases.push({
      tag: r.tag_name,
      name: r.name || r.tag_name,
      version: String(r.tag_name).replace(/^v/i, ''),
      publishedAt: r.published_at,
      prerelease: Boolean(r.prerelease),
      htmlUrl: r.html_url,
      notes: String(r.body ?? '').slice(0, 20000),
      assets,
    });
  }
  releases.sort((a, b) => Date.parse(b.publishedAt) - Date.parse(a.publishedAt));

  const doc = {
    schemaVersion: SCHEMA_VERSION,
    repository: REPO,
    releasesPageUrl: RELEASES_PAGE,
    source: 'github-api',
    checkedAt: new Date().toISOString(),
    releases,
  };
  const problems = validateReleases(doc, 'production');
  if (problems.length) throw new Error(`Fetched data failed validation:\n  - ${problems.join('\n  - ')}`);

  // Write atomically so a crash can never leave a half-written file behind.
  const tmp = `${OUT}.tmp`;
  await writeFile(tmp, JSON.stringify(doc, null, 2) + '\n');
  await rename(tmp, OUT);
  const assetCount = releases.reduce((n, r) => n + r.assets.length, 0);
  console.log(`Wrote ${releases.length} release(s), ${assetCount} installer file(s) → src/data/releases.json`);
}

main().catch(async (e) => {
  let kept = 'no existing file';
  try {
    const prev = JSON.parse(await readFile(OUT, 'utf8'));
    kept = `last validated data from ${prev.checkedAt ?? 'an unknown date'}`;
  } catch { /* nothing to keep */ }
  console.warn(`⚠ Release data not updated: ${e.message}\n  Keeping ${kept}.`);
  process.exit(STRICT ? 1 : 0);
});
