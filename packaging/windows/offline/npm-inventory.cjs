// Describe the exact packages materialized by the Windows offline npm ci.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const [project, cache] = process.argv.slice(2);
const manifest = fs.readFileSync(path.join(project, 'package-lock.json'));
const lock = JSON.parse(manifest);
const packages = [];
for (const [relative, entry] of Object.entries(lock.packages)) {
  if (!relative) continue;
  const pkgFile = path.join(project, relative, 'package.json');
  if (!fs.existsSync(pkgFile)) continue;
  const pkg = JSON.parse(fs.readFileSync(pkgFile, 'utf8'));
  if (pkg.version !== entry.version || !entry.integrity) {
    throw new Error('Unverified package ' + relative);
  }
  packages.push({
    path: relative, name: pkg.name, version: pkg.version, license: pkg.license ?? null,
    url: entry.resolved, integrity: entry.integrity,
  });
}
const lightning = packages.find(p => p.name === 'lightningcss-win32-x64-msvc');
if (lightning?.version !== '1.32.0') {
  throw new Error('Update the bundled Lightning CSS source archive for the current lockfile.');
}
const result = {
  platform: 'win32-x64',
  lockfileSha256: crypto.createHash('sha256').update(manifest).digest('hex'),
  packages,
};
fs.writeFileSync(path.join(cache, 'packages.json'), JSON.stringify(result, null, 2) + '\n');
