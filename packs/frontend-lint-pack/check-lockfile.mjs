// Lockfile lint (Security Tier 3, ST-FE-DEP-03): every resolved
// package must come from the public npm registry over https and carry
// an integrity hash. Catches lockfile tampering that redirects a
// dependency to an attacker-controlled tarball. No dependencies: run
// with `node check-lockfile.mjs [package-lock.json]`.
import { readFileSync } from 'node:fs';

const path = process.argv[2] ?? 'package-lock.json';
const lock = JSON.parse(readFileSync(path, 'utf8'));
const packages = lock.packages ?? {};
let failures = 0;

for (const [name, entry] of Object.entries(packages)) {
  if (!name || entry.link) continue;
  const resolved = entry.resolved ?? '';
  if (!resolved.startsWith('https://registry.npmjs.org/')) {
    console.error(`lockfile: ${name} resolves outside registry.npmjs.org: ${resolved || '(missing)'}`);
    failures += 1;
  }
  if (!entry.integrity) {
    console.error(`lockfile: ${name} has no integrity hash`);
    failures += 1;
  }
}

if (failures > 0) {
  console.error(`lockfile: ${failures} problem(s) in ${path}`);
  process.exit(1);
}
console.log(`lockfile: ok (${Object.keys(packages).length} entries, registry + integrity verified)`);
