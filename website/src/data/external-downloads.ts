// Installers shared somewhere other than GitHub Releases. Set by hand.
//
// An entry is offered only while the latest GitHub release has no installer
// for that platform. As soon as one is published there, the GitHub file is
// offered instead and the entry here is ignored (see src/lib/downloads.ts).
// Delete an entry when its link stops being shared.
//
// Every fact below was read from the file itself, not from its name.
//
// macOS:
//   size         Google Drive's size for the shared file, in bytes. It is the
//                same as dist/NCExplorer-1.0.0-macos.dmg from build.py.
//   sha256       `shasum -a 256 dist/NCExplorer-1.0.0-macos.dmg`
//   arch         `lipo -archs NCExplorer.app/Contents/MacOS/NCExplorer` → arm64
//   requirements The highest minimum macOS (LC_BUILD_VERSION minos) of any
//                binary in the app is 15.0 (Rasterio), and 26.0 for the bundled
//                CDO in Contents/Resources/cdo_bundle/. When the bundled CDO
//                cannot run, the app uses a CDO from PATH or
//                /opt/homebrew/bin (ncexplorer_toolkit/core/nc_integration.py).
//
// Windows:
//   size, sha256 Of the shared file, downloaded from Google Drive. The checksum
//                is the same as in NCExplorer.exe.sha256, shared beside it.
//   version      ncexplorer_toolkit/__version__.py inside the .exe → 1.0.0
//   arch         PE header → x86-64
//   kind         A PyInstaller one-file app, not an installer. It contains
//                neither CDO nor provision_cdo_wsl.sh, so `--repair-cdo` cannot
//                set CDO up, and the app stops with "Startup Error" when it
//                finds no CDO (NCExplorerIntegration.__init__). The PE header
//                has no signature and says "console", hence the extra window.
//   requirements `wsl --install` needs Windows 10 version 2004 or later.
import type { Asset } from '../lib/releases';

export interface ExternalDownload {
  /** The file as the download page lists it. `url` is the share page the button opens. */
  asset: Asset;
  /** 'installer' is opened to install the app; 'app' is the app itself and runs as downloaded. */
  kind: 'installer' | 'app';
  version: string;
  /** When the file was shared (ISO 8601). */
  sharedAt: string;
  host: {
    /** Shown on the page, e.g. "Download from Google Drive". */
    name: string;
    /** Who receives the request when someone downloads (privacy page). */
    company: string;
    privacyUrl: string;
  };
  /** What happens after the button is clicked. */
  howTo: string;
  /** Who this file works for. Plain text, one sentence each. */
  requirements: string[];
}

export const EXTERNAL_DOWNLOADS: ExternalDownload[] = [
  {
    asset: {
      name: 'NCExplorer-1.0.0-macos.dmg',
      platform: 'macos',
      arch: 'arm64',
      format: 'dmg',
      size: 283553166,
      url: 'https://drive.google.com/file/d/1-77sAqfbf3TeaIIvVFETXKnZYfz-187F/view?usp=sharing',
      sha256: '0810c1b852127e8c872642ee5a6211f2750193d3daf40b86072cb9c7f96c9dfc',
      sha256Source: 'project',
    },
    kind: 'installer',
    version: '1.0.0',
    sharedAt: '2026-12-08T11:25:58Z',
    host: {
      name: 'Google Drive',
      company: 'Google',
      privacyUrl: 'https://policies.google.com/privacy',
    },
    howTo:
      'The button opens the file on Google Drive; no Google account is needed. Click Download there. Google Drive cannot scan a file this large for viruses, so it asks you to confirm: choose “Download anyway”. You can then check the file against the SHA-256 checksum above.',
    requirements: [
      'Needs an Apple silicon Mac (M1 or later) with macOS 15 Sequoia or later. On an Intel Mac, run NCExplorer from source.',
      'The CDO built into this version needs macOS 26 Tahoe or later. On macOS 15, install CDO with Homebrew (brew install cdo) and NCExplorer uses that instead.',
    ],
  },
  {
    asset: {
      name: 'NCExplorer.exe',
      platform: 'windows',
      arch: 'x64',
      format: 'exe',
      size: 330177368,
      url: 'https://drive.google.com/file/d/1SzXdc1rf9M98Fmfjlrb1JcAKb8UO0BRB/view?usp=sharing',
      sha256: 'f4fe7ee17283f81f71aac373d74a8f6ec8c91e700f955cf80254a4ed1bf6ebeb',
      sha256Source: 'project',
    },
    kind: 'app',
    version: '1.0.0',
    sharedAt: '2026-12-19T12:10:25Z',
    host: {
      name: 'Google Drive',
      company: 'Google',
      privacyUrl: 'https://policies.google.com/privacy',
    },
    howTo:
      'The button opens the file on Google Drive; no Google account is needed. Click Download there. Google Drive cannot scan a file this large for viruses, so it asks you to confirm: choose “Download anyway”. You can then check the file against the SHA-256 checksum above.',
    requirements: [
      'Needs 64-bit Windows 11, or Windows 10 version 2004 or later.',
      'CDO is not included and NCExplorer does not start without it. Set it up in WSL (Windows Subsystem for Linux) first, with the steps below.',
    ],
  },
];
