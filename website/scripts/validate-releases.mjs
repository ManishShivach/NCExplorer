#!/usr/bin/env node
// Validate src/data/releases.json (production) and src/data/releases.preview.json
// (preview fixture). Exits 1 on any problem, which stops the build.
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { validateReleases } from './release-lib.mjs';

const files = [
  ['../src/data/releases.json', 'production'],
  ['../src/data/releases.preview.json', 'preview'],
];

let failed = false;
for (const [rel, mode] of files) {
  const path = fileURLToPath(new URL(rel, import.meta.url));
  let doc;
  try {
    doc = JSON.parse(await readFile(path, 'utf8'));
  } catch (e) {
    console.error(`✗ ${rel}: cannot read or parse (${e.message})`);
    failed = true;
    continue;
  }
  const problems = validateReleases(doc, mode);
  if (problems.length) {
    failed = true;
    console.error(`✗ ${rel} (${mode}):\n  - ${problems.join('\n  - ')}`);
  } else {
    const n = doc.releases.length;
    console.log(`✓ ${rel} (${mode}): ${n} release(s), checked ${doc.checkedAt ?? 'never'}`);
  }
}
process.exit(failed ? 1 : 0);
