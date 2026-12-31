import {readFileSync, existsSync, readdirSync} from 'node:fs';
import {resolve, dirname, sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {downloadEntries, uniqueDownloadEntries, verifyArchive, assertPublishable} from './prepare-download.mjs';
const root = dirname(fileURLToPath(import.meta.url));
const html = readFileSync(resolve(root,'public/index.html'),'utf8');
const publicRoot = resolve(root,'public');
const pageFiles = readdirSync(publicRoot).filter(name => name.endsWith('.html'));
assert.ok(pageFiles.includes('privacy.html'),'Missing privacy and cookie notice');
for (const filename of pageFiles) {
  const page = readFileSync(resolve(publicRoot, filename),'utf8');
  const ids = [...page.matchAll(/\bid="([^"]+)"/g)].map(match=>match[1]);
  assert.equal(new Set(ids).size,ids.length,filename+': duplicate element ids');
  for (const match of page.matchAll(/(?:src|href)="(\/[^\"]*)"/g)) {
    const url = new URL(match[1],'https://cutroom-studio.expo.app');
    assert.equal(url.origin,'https://cutroom-studio.expo.app','Unexpected resource origin: '+match[1]);
    const path = resolve(publicRoot,'.' + decodeURIComponent(url.pathname));
    assert.ok((path === publicRoot || path.startsWith(publicRoot + sep)) && existsSync(path),'Missing public asset: '+match[1]);
    if (url.hash && (url.pathname === '/' || url.pathname.endsWith('.html'))) {
      const target = readFileSync(url.pathname === '/' ? resolve(publicRoot,'index.html') : path,'utf8');
      const targetIds = [...target.matchAll(/\bid="([^"]+)"/g)].map(item=>item[1]);
      assert.ok(targetIds.includes(decodeURIComponent(url.hash.slice(1))),'Missing linked anchor: '+match[1]);
    }
  }
  for (const match of page.matchAll(/href="#([^"]+)"/g)) assert.ok(ids.includes(match[1]),filename+': missing anchor '+match[1]);
}
const release = JSON.parse(readFileSync(resolve(root,'release.json'),'utf8'));
const zip = release.filename;
assert.match(zip, /^CUTROOM-[A-Za-z0-9.-]+\.zip$/, 'Unsafe release filename');
assert.equal(release.version, '2.3-beta');
assert.equal(release.label, '2.3 Beta');
assert.equal(release.layout, 'windows-mac-folders-v1');
assert.ok(html.includes('Double-click START CUTROOM.bat'), 'The page must explain the single download launcher');
assert.equal(JSON.parse(readFileSync(resolve(root,'package.json'),'utf8')).version, '2.3.0-beta');
assert.ok(html.includes('WINDOWS + MAC · 2.3 BETA'), 'The download must display both platforms and 2.3 Beta');
assertPublishable(release);
assert.equal(release.release_state, 'beta');
assert.equal(release.source_commit, 'a1c8a8a5bf564ee5b045db07c85226be6e03355c');
assert.equal(release.filename, 'CUTROOM-2.3-Beta-combined-a1c8a8a.zip');
assert.equal(release.platforms.windows.filename, 'CUTROOM-2.3-Beta-Windows-a1c8a8a.zip');
assert.equal(release.platforms.mac.filename, 'CUTROOM-2.3-Beta-combined-a1c8a8a.zip');
assert.equal(release.source_archive.filename, 'SOURCE-a1c8a8a.zip');
assert.equal(downloadEntries(release).length,3,'Three exact public archives must be prepared');
assert.equal(release.platforms.mac.filename, release.filename);
assert.equal(release.platforms.mac.folder,'mac','Mac uses the shared combined archive mac folder');
assert.ok(html.includes('Mac uses the combined ZIP. Extract it, open mac, then run START CUTROOM.command beside App.'), 'Explain the shared-archive Mac launcher');
assert.ok(html.includes('Public beta.') && html.includes('still need manual acceptance.'), 'Disclose beta acceptance limits');
assert.ok(html.includes('START CUTROOM.command') && html.includes('exactly two folders: windows and mac'), 'Both platform launchers must be explained');
assert.ok(html.includes('/downloads/'+zip+'"'), 'The download must match the release manifest');
assert.ok(html.includes('/downloads/'+zip+'.sha256"'), 'The checksum link must match the release manifest');
assert.ok(!html.includes('5.6.1'), 'Stale application version on the public page');
assert.match(release.sha256, /^[a-f0-9]{64}$/);
assert.ok(Number.isSafeInteger(release.bytes) && release.bytes > 0);
assert.equal(release.github_release.tag, 'v2.3-beta-20261231-studio1');
assert.equal(release.github_release.previous_public_tag, 'v2.3-beta-20261230-tracks1');
assert.equal(release.github_release.tag_commit, 'a1c8a8a5bf564ee5b045db07c85226be6e03355c');
const releaseBase = `https://github.com/VanoPeradze/cutroom/releases/download/${release.github_release.tag}/`;
const retained = JSON.parse(readFileSync(resolve(root,'retained-downloads.json'),'utf8'));
const retainedTags = new Map([
  ...["CUTROOM-2.3-Beta-Windows-bb377c3.zip", "CUTROOM-2.3-Beta-combined-bb377c3.zip", "SOURCE-bb377c3.zip"].map(filename=>[filename,'v2.3-beta-20261230-tracks1']),
  ...["CUTROOM-2.2-Beta-Windows-bf807cf.zip", "CUTROOM-2.2-Beta-combined-bf807cf.zip", "SOURCE-bf807cf.zip"].map(filename=>[filename,'v2.2-beta-20261230-story1']),
  ...["CUTROOM-2.1-Beta-Windows-44440cb.zip", "CUTROOM-2.1-Beta-combined-44440cb.zip", "SOURCE-44440cb.zip"].map(filename=>[filename,'v2.1-beta-20261228-director1']),
  ...["CUTROOM-2.0-Beta-Windows-d092c85.zip", "CUTROOM-2.0-Beta-combined-d092c85.zip", "SOURCE-d092c85.zip"].map(filename=>[filename,'v2.0-beta-20261222-review1']),
  ...["CUTROOM-1.9-Beta-Windows-67407b9.zip", "CUTROOM-1.9-Beta-combined-67407b9.zip", "SOURCE-67407b9.zip"].map(filename=>[filename,'v1.9-beta-20261221-captions1']),
  ...["CUTROOM-1.8-Beta-Windows-2b43dcd.zip", "CUTROOM-1.8-Beta-combined-2b43dcd.zip", "SOURCE-2b43dcd.zip"].map(filename=>[filename,'v1.8-beta-20261215-flow1']),
  ...["CUTROOM-1.7-Beta-Windows-ddeb738.zip", "CUTROOM-1.7-Beta-combined-ddeb738.zip", "SOURCE-ddeb738.zip"].map(filename=>[filename,'v1.7-beta-20261215-shot1']),
  ...["CUTROOM-1.6-Beta-Windows-f282eaf.zip", "CUTROOM-1.6-Beta-combined-f282eaf.zip", "SOURCE-f282eaf.zip"].map(filename=>[filename,'v1.6-beta-20261215-sync1']),
  ...["CUTROOM-1.5-Beta-Windows-952e9de.zip", "CUTROOM-1.5-Beta-combined-952e9de.zip", "SOURCE-952e9de.zip"].map(filename=>[filename,'v1.5-beta-20261215-drafts1']),
  ...["CUTROOM-1.4-Beta-Windows-92f0ac3.zip", "CUTROOM-1.4-Beta-combined-92f0ac3.zip", "SOURCE-92f0ac3.zip"].map(filename=>[filename,'v1.4-beta-20261215-studio1']),
  ...["CUTROOM-1.3-Beta-Windows-1f4b8bf.zip", "CUTROOM-1.3-Beta-combined-1f4b8bf.zip", "SOURCE-1f4b8bf.zip"].map(filename=>[filename,'v1.3-beta-20261214-review1']),
  ...["CUTROOM-1.3-Beta-Windows-7904a45.zip", "CUTROOM-1.3-Beta-combined-7904a45.zip", "SOURCE-7904a45.zip"].map(filename=>[filename,'v1.3-beta-20261212-editor2']),
  ...["CUTROOM-1.3-Beta-Windows-cdbf6a8.zip", "CUTROOM-1.3-Beta-combined-cdbf6a8.zip", "SOURCE-c857aaa.zip"].map(filename=>[filename,'v1.3-beta-20261128-clips2']),
  ...["CUTROOM-1.3-Beta-Windows-e9b6997.zip", "CUTROOM-1.3-Beta-combined-e9b6997.zip", "SOURCE-cdd1e83.zip"].map(filename=>[filename,'v1.3-beta-20261128-editor1']),
  ...['CUTROOM-1.3-Beta-Windows-4a9a5d9.zip','CUTROOM-1.3-Beta-combined-4a9a5d9.zip','SOURCE-4a9a5d9.zip'].map(filename=>[filename,'v1.3-beta-20261124-source-b1']),
  ...['CUTROOM-1.3-Beta-Windows-ba67003.zip','CUTROOM-1.3-Beta-combined-ba67003.zip','SOURCE-ba67003.zip'].map(filename=>[filename,'v1.3-beta-20261111-hebrew1']),
  ...['CUTROOM-1.3-Beta-Windows-4fc52ae.zip','CUTROOM-1.3-Beta-combined-4fc52ae.zip','SOURCE-4fc52ae.zip'].map(filename=>[filename,'v1.3-beta-20261111-gray1']),
  ...['CUTROOM-1.3-Beta-Windows-d2c6f6f.zip','CUTROOM-1.3-Beta-combined-d2c6f6f.zip','SOURCE-d2c6f6f.zip'].map(filename=>[filename,'v1.3-beta-20261108-studio1']),
  ...['CUTROOM-1.3-Beta-Windows-2dacba3.zip','CUTROOM-1.3-Beta-combined-2dacba3.zip','SOURCE-2dacba3.zip'].map(filename=>[filename,'v1.3-beta-20261107-editor1']),
  ...['CUTROOM-1.3-Beta-Windows-34113eb.zip','CUTROOM-1.3-Beta-combined-34113eb.zip','SOURCE-34113eb.zip'].map(filename=>[filename,'v1.3-beta-20261106-stability1']),
  ...['CUTROOM-1.3-Beta-Windows-7a14fc0.zip','CUTROOM-1.3-Beta-combined-7a14fc0.zip','SOURCE-7a14fc0.zip'].map(filename=>[filename,'v1.3-beta-20261105-installfix1']),
  ['CUTROOM-1.3-Beta-Windows-3caa23d.zip','v1.3-beta-20261103-ui2'],
  ['CUTROOM-1.3-Beta-combined-3caa23d.zip','v1.3-beta-20261103-ui2'],
  ['SOURCE-3caa23d.zip','v1.3-beta-20261103-ui2'],
  ['CUTROOM-1.3-Beta-Windows-538eef2.zip','v1.3-beta-20261102-ui1'],
  ['CUTROOM-1.3-Beta-combined-538eef2.zip','v1.3-beta-20261102-ui1'],
  ['SOURCE-538eef2.zip','v1.3-beta-20261102-ui1'],
  ['CUTROOM-1.3-Beta-combined-review-bd62ec2.zip','v1.3-beta-20261025-audiofix1'],
  ['CUTROOM-1.3-Beta-Windows-review-bd62ec2.zip','v1.3-beta-20261025-audiofix1'],
  ['SOURCE-bd62ec2.zip','v1.3-beta-20261025-audiofix1'],
  ['CUTROOM-1.2-Beta-Windows-review-ad3259b.zip','v1.2-beta-20261024-update1'],
  ['CUTROOM-1.2-Beta-combined-review-ad3259b.zip','v1.2-beta-20261024-update1'],
  ['SOURCE-ad3259b.zip','v1.2-beta-20261024-update1'],
  ['CUTROOM-1.2-Beta-20261022-maintenance1.zip','v1.2-beta-20261022-maintenance1'],
  ['CUTROOM-1.2-Beta-Windows-20261022-maintenance1.zip','v1.2-beta-20261022-maintenance1'],
  ['CUTROOM-1.2-Beta-Mac-20261022-maintenance1.zip','v1.2-beta-20261022-maintenance1'],
  ['SOURCE-203d164.zip','v1.2-beta-20261022-maintenance1'],
  ...['CUTROOM-1.2-Beta-20261019-hotfix1.zip','CUTROOM-1.2-Beta-Windows-20261019-hotfix1.zip','CUTROOM-1.2-Beta-Mac-20261019-hotfix1.zip','SOURCE-20261019-hotfix1.zip'].map(filename=>[filename,'v1.2-beta-20261019-hotfix1']),
  ...['CUTROOM-1.1-Beta.zip','CUTROOM-1.1-Beta-Windows.zip','CUTROOM-1.1-Beta-Mac.zip'].map(filename=>[filename,'v1.1-beta-20261011']),
  ...['CUTROOM-1.2-Beta.zip','CUTROOM-1.2-Beta-Windows.zip','CUTROOM-1.2-Beta-Mac.zip'].map(filename=>[filename,'v1.2-beta-20261015']),
  ...['CUTROOM-1.2-Beta-Windows-review-fe35453.zip','CUTROOM-1.2-Beta-combined-review-fe35453.zip','SOURCE-fe35453.zip'].map(filename=>[filename,'v1.2-beta-20261018']),
  ...['CUTROOM-1.2-Beta-20261019.zip','CUTROOM-1.2-Beta-Windows-20261019.zip','CUTROOM-1.2-Beta-Mac-20261019.zip','SOURCE-20261019.zip'].map(filename=>[filename,'v1.2-beta-20261019']),
]);
assert.deepEqual(retained.map(entry=>entry.filename).sort(),[...retainedTags.keys()].sort(),'Preserve all 96 historical archives including the preceding live website downloads');
uniqueDownloadEntries([...downloadEntries(release), ...retained]);
for (const entry of downloadEntries(release)) {
  assert.equal(entry.url, releaseBase + entry.filename);
  assert.ok(html.includes('href="'+entry.url+'"'), 'Missing tag-specific GitHub primary download');
  assert.deepEqual(entry.mirrors, ['https://cutroom-studio.expo.app/downloads/'+entry.filename]);
  assert.ok(html.includes('href="/downloads/'+entry.filename+'"'), 'Missing preserved Expo mirror link');
  assert.ok(html.includes('/downloads/'+entry.filename+'.sha256"'), 'Missing exact checksum link');
  const bytes = readFileSync(resolve(root,'public/downloads',entry.filename));
  verifyArchive(bytes, entry);
  const sidecar = readFileSync(resolve(root,'public/downloads',entry.filename+'.sha256'),'utf8').trim().split(/\s+/);
  assert.equal(sidecar[0], entry.sha256);
  assert.equal(sidecar[1], entry.filename);
}
for (const entry of retained) {
  if (/4a9a5d9|ba67003|e9b6997|cdd1e83|cdbf6a8|c857aaa|7904a45|1f4b8bf|92f0ac3|952e9de|f282eaf|ddeb738|2b43dcd|67407b9|d092c85|44440cb|bf807cf|bb377c3/.test(entry.filename)) {
    assert.equal(entry.url, `https://github.com/VanoPeradze/cutroom/releases/download/${retainedTags.get(entry.filename)}/${entry.filename}`);
    assert.deepEqual(entry.mirrors,[`https://cutroom-studio.expo.app/downloads/${entry.filename}`]);
  } else {
    assert.equal(entry.github_url,`https://github.com/VanoPeradze/cutroom/releases/download/${retainedTags.get(entry.filename)}/${entry.filename}`);
    assert.equal(entry.url,`https://cutroom-studio--${entry.filename.includes('4fc52ae') ? 'nbymjtivwx' : entry.filename.includes('d2c6f6f') ? 'oz9pego43i' : entry.filename.includes('2dacba3') ? 'o6r0sixwri' : 'cfqtj1cb86'}.expo.app/downloads/${entry.filename}`);
  }
  verifyArchive(readFileSync(resolve(root,'public/downloads',entry.filename)),entry);
  const sidecar = readFileSync(resolve(root,'public/downloads',entry.filename+'.sha256'),'utf8').trim().split(/\s+/);
  assert.equal(sidecar[0],entry.sha256);
  assert.equal(sidecar[1],entry.filename);
}
assert.ok(!html.includes('127.0.0.1')&&!html.includes('C:/Users/'),'Local-only reference leaked');
const {expo}=JSON.parse(readFileSync(resolve(root,'app.json'),'utf8'));
assert.equal(expo.web.output,'static','Only the static website may be deployed');
assert.ok(expo.extra?.eas?.projectId,'Expo project must be linked before publishing');
const canonicalTag = html.match(/<link\b[^>]*\brel=["']canonical["'][^>]*>/i)?.[0];
assert.equal(canonicalTag?.match(/\bhref=["']([^"']+)["']/i)?.[1], 'https://cutroom-studio.expo.app/', 'Canonical must point to the Expo website');
assert.ok(!html.includes('chatgpt.site'),'The public page must not refer visitors to the previous host');
console.log('Verified: all public pages, privacy notice, local assets, anchors, unique IDs, Expo config and exact approved download.');
