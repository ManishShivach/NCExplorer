// Shared helpers for the release metadata pipeline.
// GitHub Releases is the single source of truth: nothing here invents a
// version, a size, a URL or a checksum.

export const REPO = 'ManishShivach/NCExplorer';
export const RELEASES_PAGE = `https://github.com/${REPO}/releases`;
export const DOWNLOAD_PREFIX = `https://github.com/${REPO}/releases/download/`;
export const PREVIEW_PREFIX = 'https://example.invalid/preview-only/';
export const SCHEMA_VERSION = 1;

export const PLATFORMS = ['macos', 'windows', 'linux', 'other'];
const SHA256 = /^[a-f0-9]{64}$/;

/** Files that carry checksums rather than software. */
export function isChecksumFile(name) {
  const n = name.toLowerCase();
  return n.endsWith('.sha256') || n.endsWith('.sha256sum') || /^sha256sums(\.txt)?$/.test(n) || n === 'checksums.txt';
}

/**
 * Work out platform, architecture and format from an asset's file name.
 * Anything that cannot be classified confidently is reported as unknown
 * (arch: null, platform: 'other') rather than guessed.
 */
export function classifyAsset(name) {
  const n = name.toLowerCase();
  let format = null;
  const formats = [
    ['.appimage', 'AppImage'], ['.dmg', 'dmg'], ['.pkg', 'pkg'], ['.msi', 'msi'], ['.exe', 'exe'],
    ['.deb', 'deb'], ['.rpm', 'rpm'], ['.flatpak', 'flatpak'], ['.tar.gz', 'tar.gz'], ['.tgz', 'tar.gz'],
    ['.tar.xz', 'tar.xz'], ['.zip', 'zip'],
  ];
  for (const [ext, label] of formats) if (n.endsWith(ext)) { format = label; break; }

  let platform = 'other';
  if (/(macos|mac-os|darwin|osx|apple)/.test(n) || ['dmg', 'pkg'].includes(format ?? '')) platform = 'macos';
  else if (/(windows|win64|win32|win-|-win\b)/.test(n) || ['exe', 'msi'].includes(format ?? '')) platform = 'windows';
  else if (/linux/.test(n) || ['AppImage', 'deb', 'rpm', 'flatpak'].includes(format ?? '')) platform = 'linux';

  let arch = null;
  if (/(arm64|aarch64|apple-silicon|applesilicon)/.test(n)) arch = 'arm64';
  else if (/(x86_64|x86-64|amd64|x64|intel)/.test(n)) arch = 'x64';
  else if (/universal/.test(n)) arch = 'universal';

  return { platform, arch, format };
}

/** Extract the first SHA-256 hex digest from a sidecar or SHA256SUMS text for a given file. */
export function parseChecksumText(text, fileName) {
  const lines = String(text).split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  // "hash  filename" (sha256sum format) — prefer the line naming this file.
  for (const line of lines) {
    const m = line.match(/^([a-fA-F0-9]{64})\s+\*?(.+)$/);
    if (m && m[2].trim() === fileName) return m[1].toLowerCase();
  }
  // A sidecar that holds a bare hash, or a single "hash  name" line.
  if (lines.length === 1) {
    const m = lines[0].match(/([a-fA-F0-9]{64})/);
    if (m) return m[1].toLowerCase();
  }
  return null;
}

/**
 * Validate a releases document. Returns a list of problems (empty = valid).
 * `mode` is 'production' or 'preview'.
 */
export function validateReleases(doc, mode = 'production') {
  const errors = [];
  const err = (m) => errors.push(m);
  if (!doc || typeof doc !== 'object') return ['Document is not an object'];
  if (doc.schemaVersion !== SCHEMA_VERSION) err(`schemaVersion must be ${SCHEMA_VERSION}`);
  if (doc.repository !== REPO) err(`repository must be ${REPO}`);
  if (mode === 'production' && doc.source !== 'github-api') err(`production data must come from github-api (got ${doc.source})`);
  if (mode === 'preview' && doc.source !== 'preview-fixture') err('preview data must declare source "preview-fixture"');
  if (doc.checkedAt !== null && Number.isNaN(Date.parse(doc.checkedAt))) err('checkedAt is not a date');
  if (!Array.isArray(doc.releases)) return [...errors, 'releases must be an array'];

  const prefix = mode === 'preview' ? PREVIEW_PREFIX : DOWNLOAD_PREFIX;
  doc.releases.forEach((r, i) => {
    const at = `releases[${i}]`;
    if (!r.tag || typeof r.tag !== 'string') err(`${at}.tag missing`);
    if (Number.isNaN(Date.parse(r.publishedAt))) err(`${at}.publishedAt is not a date`);
    if (typeof r.prerelease !== 'boolean') err(`${at}.prerelease must be boolean`);
    if (mode === 'production' && !String(r.htmlUrl).startsWith(`https://github.com/${REPO}/releases/tag/`)) err(`${at}.htmlUrl is not a release page of ${REPO}`);
    if (!Array.isArray(r.assets)) { err(`${at}.assets must be an array`); return; }
    r.assets.forEach((a, j) => {
      const aat = `${at}.assets[${j}]`;
      if (!a.name) err(`${aat}.name missing`);
      if (!PLATFORMS.includes(a.platform)) err(`${aat}.platform invalid`);
      if (!Number.isInteger(a.size) || a.size <= 0) err(`${aat}.size must be a positive integer`);
      if (typeof a.url !== 'string' || !a.url.startsWith(prefix)) err(`${aat}.url must start with ${prefix}`);
      if (a.sha256 !== null && !SHA256.test(a.sha256)) err(`${aat}.sha256 must be 64 lowercase hex characters or null`);
    });
  });
  return errors;
}
