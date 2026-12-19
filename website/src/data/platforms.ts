// Per-platform wording. Availability itself is never written here: it comes
// from src/data/releases.json (GitHub Releases) or, for an installer shared
// elsewhere, src/data/external-downloads.ts (see src/lib/downloads.ts).
// Status notes reflect docs/packaging_platform_support.md in the repository.
import type { Platform } from '../lib/releases';

export interface PlatformInfo {
  id: Exclude<Platform, 'other'>;
  name: string;
  /** Shown when no installer for this platform is published. */
  unavailableNote: string;
  /** How CDO is provided when running from source on this OS. */
  cdoFromSource: { note: string; command?: string };
}

export const PLATFORMS: PlatformInfo[] = [
  {
    id: 'macos',
    name: 'macOS',
    unavailableNote:
      'No macOS installer has been published yet. The macOS build bundles its own CDO, so once released it will not need anything else installed. Until then, run NCExplorer from source.',
    cdoFromSource: { note: 'Install CDO with Homebrew:', command: 'brew install cdo' },
  },
  {
    id: 'windows',
    name: 'Windows',
    unavailableNote:
      'No Windows installer has been published yet. The Windows installer is in development and has not been tested on Windows. On Windows, CDO runs inside WSL (Windows Subsystem for Linux).',
    cdoFromSource: {
      note: 'CDO is not distributed as a native Windows program. Install a Linux distribution with WSL, then install CDO inside it — NCExplorer finds a WSL-hosted cdo automatically:',
      command: 'sudo apt install cdo',
    },
  },
  {
    id: 'linux',
    name: 'Linux',
    unavailableNote:
      'No Linux package has been published yet. On Linux, NCExplorer currently runs from source with CDO installed from your distribution.',
    cdoFromSource: { note: 'On Debian or Ubuntu:', command: 'sudo apt install cdo' },
  },
];

/** Format label for a file that is the app itself rather than an installer. */
export const APP_FORMAT_LABEL = 'App, no installer (.exe)';

export const FORMAT_LABEL: Record<string, string> = {
  dmg: 'Disk image (.dmg)',
  pkg: 'Installer package (.pkg)',
  exe: 'Installer (.exe)',
  msi: 'Installer (.msi)',
  AppImage: 'AppImage',
  deb: 'Debian package (.deb)',
  rpm: 'RPM package (.rpm)',
  flatpak: 'Flatpak',
  zip: 'ZIP archive',
  'tar.gz': 'Tarball (.tar.gz)',
  'tar.xz': 'Tarball (.tar.xz)',
};
