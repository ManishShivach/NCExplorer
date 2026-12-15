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

/** Platforms whose installer is currently offered from outside GitHub Releases. */
export const sharedElsewhere: { platform: PlatformInfo; external: ExternalDownload }[] = PLATFORMS.flatMap((p) => {
  const external = offerFor(p.id)?.external;
  return external ? [{ platform: p, external }] : [];
});

/** e.g. "The macOS installer is currently shared on Google Drive." — null when every download is on GitHub. */
export const sharedElsewhereSentence: string | null = sharedElsewhere.length
  ? sharedElsewhere.map(({ platform, external }) => `The ${platform.name} installer is currently shared on ${external.host.name}.`).join(' ')
  : null;
