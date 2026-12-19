// What each platform's download button offers. GitHub Releases always wins:
// a hand-set download from src/data/external-downloads.ts is offered only for
// a platform whose latest release has no installer.
import { PLATFORMS, type PlatformInfo } from '../data/platforms';
import { EXTERNAL_DOWNLOADS, type ExternalDownload } from '../data/external-downloads';
import { assetsFor, latestRelease, type Asset, type Platform, type Release } from './releases';

export interface Offer {
  assets: Asset[];
  /** Version, date and pre-release flag of what is offered. */
  release: Pick<Release, 'version' | 'prerelease' | 'publishedAt'>;
  /** Set when the files are shared outside GitHub Releases. */
  external: ExternalDownload | null;
}

export function offerFor(platform: Platform): Offer | null {
  const assets = assetsFor(platform);
  if (latestRelease && assets.length) return { assets, release: latestRelease, external: null };
  const ext = EXTERNAL_DOWNLOADS.find((d) => d.asset.platform === platform);
  if (ext) {
    return {
      assets: [ext.asset],
      release: { version: ext.version, prerelease: false, publishedAt: ext.sharedAt },
      external: ext,
    };
  }
  return null;
}

/** Hosts outside GitHub Releases that downloads are currently offered from, with the platforms on each. */
export const sharedElsewhere: { host: ExternalDownload['host']; platforms: PlatformInfo[] }[] = [];
for (const platform of PLATFORMS) {
  const host = offerFor(platform.id)?.external?.host;
  if (!host) continue;
  const known = sharedElsewhere.find((s) => s.host.name === host.name);
  if (known) known.platforms.push(platform);
  else sharedElsewhere.push({ host, platforms: [platform] });
}

/** e.g. "The macOS and Windows downloads are currently shared on Google Drive." */
export function sharedSentence({ host, platforms }: (typeof sharedElsewhere)[number]): string {
  const names = new Intl.ListFormat('en-GB').format(platforms.map((p) => p.name));
  return `The ${names} ${platforms.length > 1 ? 'downloads are' : 'download is'} currently shared on ${host.name}.`;
}

/** One sentence per host; null when every download is on GitHub. */
export const sharedElsewhereSentence: string | null = sharedElsewhere.length
  ? sharedElsewhere.map(sharedSentence).join(' ')
  : null;
