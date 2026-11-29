// The macOS PROJ repair script, read at build time from the repository
// (scripts/fix_ncexplorer_proj.sh, one level above website/). The site never
// keeps its own copy: the download, the size, the checksum and the inline
// listing all come from that one file, so they cannot drift apart.
//
// If the file is missing, `available` is false and the FAQ shows an
// "unavailable" state instead of a download link (no dead links).
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { root } from 'astro:config/server';

export const REPAIR_SCRIPT_NAME = 'fix_ncexplorer_proj.sh';
/** Path inside the repository, as shown to readers. */
export const REPAIR_SCRIPT_REPO_PATH = `scripts/${REPAIR_SCRIPT_NAME}`;

export type RepairScript =
  | { available: true; content: string; bytes: number; lines: number; sha256: string }
  | { available: false; reason: string };

function load(): RepairScript {
  const file = fileURLToPath(new URL(`../${REPAIR_SCRIPT_REPO_PATH}`, root));
  let content: string;
  try {
    content = readFileSync(file, 'utf8');
  } catch {
    return { available: false, reason: `${REPAIR_SCRIPT_REPO_PATH} was not found when the site was built.` };
  }
  // A script with Windows line endings fails in bash ("$'\r': command not
  // found"). Refuse to publish one rather than ship a broken download.
  if (content.includes('\r')) {
    throw new Error(`${REPAIR_SCRIPT_REPO_PATH} contains CR characters. Convert it to Unix (LF) line endings before building.`);
  }
  if (!content.startsWith('#!/usr/bin/env bash\n')) {
    throw new Error(`${REPAIR_SCRIPT_REPO_PATH} does not start with "#!/usr/bin/env bash".`);
  }
  const buf = Buffer.from(content, 'utf8');
  return {
    available: true,
    content,
    bytes: buf.length,
    lines: content.split('\n').length - (content.endsWith('\n') ? 1 : 0),
    sha256: createHash('sha256').update(buf).digest('hex'),
  };
}

export const repairScript: RepairScript = load();
