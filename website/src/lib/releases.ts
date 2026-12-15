// Loads release metadata at build time. Production builds always use
// src/data/releases.json (generated from the GitHub Releases API). The preview
// fixture is used only under `astro dev` with NCE_PREVIEW_RELEASES=1.
import production from '../data/releases.json';
import preview from '../data/releases.preview.json';

export type Platform = 'macos' | 'windows' | 'linux' | 'other';

export interface Asset {
  name: string;
  platform: Platform;
  arch: 'arm64' | 'x64' | 'universal' | null;
  format: string | null;
  size: number;
  url: string;
  updatedAt?: string;
  sha256: string | null;
  /** 'project': set by hand for a file shared outside GitHub Releases (src/data/external-downloads.ts). */
  sha256Source: 'github-digest' | 'sidecar' | 'sums-file' | 'project' | null;
}

export interface Release {
  tag: string;
  name: string;
  version: string;
  publishedAt: string;
  prerelease: boolean;
  htmlUrl: string;
  notes: string;
  assets: Asset[];
}

export interface ReleaseData {
  source: 'github-api' | 'preview-fixture';
  checkedAt: string | null;
  releasesPageUrl: string;
  releases: Release[];
}

const usePreview = import.meta.env.DEV && process.env.NCE_PREVIEW_RELEASES === '1';

export const releaseData: ReleaseData = (usePreview ? preview : production) as ReleaseData;
export const isPreviewData = releaseData.source === 'preview-fixture';

/** Newest published, non-prerelease release; null if none exists. */
export const latestRelease: Release | null = releaseData.releases.find((r) => !r.prerelease) ?? null;

export function assetsFor(platform: Platform, release: Release | null = latestRelease): Asset[] {
  return release ? release.assets.filter((a) => a.platform === platform) : [];
}

export function formatBytes(bytes: number): string {
  const units = ['B', 'KB', 'MB', 'GB'];
  let v = bytes;
  let i = 0;
  while (v >= 1000 && i < units.length - 1) { v /= 1000; i++; }
  return `${v >= 100 || i === 0 ? Math.round(v) : v.toFixed(1)} ${units[i]}`;
}

export function formatDate(iso: string | null): string {
  if (!iso) return 'not yet checked';
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
}

export const ARCH_LABEL: Record<string, string> = {
  arm64: 'Apple silicon / ARM64',
  x64: 'x86-64 (Intel/AMD)',
  universal: 'Universal',
};

export function archLabel(asset: Asset): string {
  if (!asset.arch) return 'Not stated in file name';
  if (asset.platform === 'macos' && asset.arch === 'arm64') return 'Apple silicon (M1 or later)';
  if (asset.platform === 'macos' && asset.arch === 'x64') return 'Intel';
  return ARCH_LABEL[asset.arch] ?? asset.arch;
}

/**
 * Release notes are Markdown written on GitHub. They are turned into a small,
 * safe structure (headings, paragraphs, bullet lists) and rendered through
 * Astro's escaping — no raw HTML from GitHub ever reaches the page.
 */
export type NoteBlock =
  | { kind: 'heading'; text: string }
  | { kind: 'paragraph'; text: string }
  | { kind: 'list'; items: string[] };

export function parseNotes(md: string): NoteBlock[] {
  const blocks: NoteBlock[] = [];
  const strip = (s: string) => s.replace(/[*_`]/g, '').replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').trim();
  let list: string[] | null = null;
  let para: string[] = [];
  const flushPara = () => { if (para.length) { blocks.push({ kind: 'paragraph', text: strip(para.join(' ')) }); para = []; } };
  const flushList = () => { if (list) { blocks.push({ kind: 'list', items: list }); list = null; } };
  for (const raw of md.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) { flushPara(); flushList(); continue; }
    const h = line.match(/^#{1,6}\s+(.*)$/);
    const li = line.match(/^[-*+]\s+(.*)$/);
    if (h) { flushPara(); flushList(); blocks.push({ kind: 'heading', text: strip(h[1]) }); }
    else if (li) { flushPara(); (list ??= []).push(strip(li[1])); }
    else { flushList(); para.push(line); }
  }
  flushPara(); flushList();
  return blocks;
}
