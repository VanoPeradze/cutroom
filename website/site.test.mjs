import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';
import {downloadEntries, assertPublishable} from './prepare-download.mjs';

const html = readFileSync(new URL('./public/index.html', import.meta.url), 'utf8');
const privacy = readFileSync(new URL('./public/privacy.html', import.meta.url), 'utf8');
const css = readFileSync(new URL('./public/styles.css', import.meta.url), 'utf8');
const script = readFileSync(new URL('./public/site.js', import.meta.url), 'utf8');
const repository = 'https://github.com/VanoPeradze/cutroom';

function region(tag, id) {
  const selector = id ? `[^>]*\\bid=["']${id}["']` : '';
  const match = html.match(new RegExp(`<${tag}\\b${selector}[^>]*>([\\s\\S]*?)</${tag}>`, 'i'));
  assert.ok(match, `Missing ${id ? `#${id}` : tag} region`);
  return match[1];
}

function linksTo(markup, url) {
  return [...markup.matchAll(/<a\b([^>]*)>([\s\S]*?)<\/a>/gi)]
    .filter(link => link[1].match(/\bhref=["']([^"']+)["']/i)?.[1] === url);
}

function assertLocalized(link) {
  assert.match(link[0], /\bdata-he=["'][^"']*[\u0590-\u05ff][^"']*["']/);
  // Assert visible text in this static fixture; this is not an HTML sanitizer.
  assert.match(link[0], />[^<>]*[A-Za-z][^<>]*</, 'The default link text must be English');
}

test('the 2.3 beta uses exact Windows, shared Mac/combined and source downloads', () => {
  const release = JSON.parse(readFileSync(new URL('./release.json', import.meta.url), 'utf8'));
  const buttons = [...html.matchAll(/<a\b[^>]*class="(?:button|[^"]* button)(?: [^"]*)?"[^>]*>/g)];
  assert.equal(buttons.length, 2);
  assert.equal(new Set(buttons.map(row => row[0].match(/href="([^"]+)"/)[1])).size, 2);
  for (const platform of ['windows', 'mac']) {
    const entry = release.platforms[platform];
    const links = linksTo(html, entry.url).filter(link => /\bdownload-link\b/.test(link[1]));
    assert.equal(links.length, 1);
    assert.match(links[0][1], /\bdownload-link\b/);
    assert.doesNotMatch(links[0][1], /\sdownload(?:\s|=|$)/, 'Cross-origin downloads rely on GitHub attachment headers');
    assertLocalized(links[0]);
    const mirror = linksTo(region('details', 'install-help'), `/downloads/${entry.filename}`).filter(link => link[2].includes(platform === 'mac' ? 'Mac mirror' : 'Windows mirror'));
    assert.equal(mirror.length, 1);
    assertLocalized(mirror[0]);
    assert.match(mirror[0][2], /mirror/i);
    assert.ok(linksTo(html, `/downloads/${entry.filename}.sha256`).length >= 1);
  }
  assert.equal(release.filename, 'CUTROOM-2.3-Beta-combined-a1c8a8a.zip');
  assert.equal(release.platforms.windows.filename, 'CUTROOM-2.3-Beta-Windows-a1c8a8a.zip');
  assert.equal(release.platforms.mac.filename, 'CUTROOM-2.3-Beta-combined-a1c8a8a.zip');
  assert.equal(release.platforms.mac.filename, release.filename);
  assert.equal(release.platforms.mac.folder,'mac', 'Mac uses the shared combined archive mac folder');
  assert.equal(linksTo(html, release.url).length, 2); // Optional combined ZIP help link, separate from the Mac button.
  assert.equal(linksTo(html, `/downloads/${release.filename}`).length, 2);
  assert.equal(linksTo(html, `/downloads/${release.filename}.sha256`).length, 2);
  assert.match(html, /Mac uses the combined ZIP\. Extract it, open mac, then run START CUTROOM\.command beside App\./);
  assert.match(region('details', 'install-help'), /The optional combined ZIP has exactly two folders: windows and mac/);
  const source = release.source_archive;
  assert.equal(source.filename, 'SOURCE-a1c8a8a.zip');
  for (const url of [source.url, `/downloads/${source.filename}`, `/downloads/${source.filename}.sha256`]) assert.equal(linksTo(html,url).length,1);
  assert.equal(downloadEntries(release).length,3);
  assert.ok(html.includes('2.3 Beta · Independent tracks'));
  const update = region('details', 'update-status');
  assert.match(update, /Preview up to three excerpts.*only when you accept one/);
  assert.match(update, /Jump to start or Last 4 seconds/);
  assert.ok(update.includes("2.3 Beta \u00b7 Independent tracks"));
  assert.match(update, /lightweight proxies/);
  assert.match(update, /Make proxy.*on disk/);
  assert.match(update, /Make proxy.*מקום נוסף בדיסק/);
  assert.ok(html.includes('docs/BETA_FEEDBACK.md#compare-two-drafts'));
  assert.match(update, /video scopes and live LUT previews/);
  assert.match(update, /Grouped editing controls, transcript edits, animated captions/);
  assert.match(update, /Export main timeline cuts and selected source audio as FCPXML or EDL/);
  assert.doesNotMatch(html, /In review|public 1\.2 beta until|not in the downloads yet/i);
  assert.doesNotMatch(html, /href="[^"]*Linux[^"\n]*\.zip/i);
  assert.ok(linksTo(html, `${repository}/blob/master/docs/PLATFORMS.md#linux-source-based-development-path`).length);
});

test('download metadata pins a dated release and preserves Expo mirrors and provenance', () => {
  const release = JSON.parse(readFileSync(new URL('./release.json', import.meta.url), 'utf8'));
  assert.equal(release.github_release.tag, 'v2.3-beta-20261231-studio1');
  assert.equal(release.github_release.previous_public_tag, 'v2.3-beta-20261230-tracks1');
  assert.equal(release.github_release.tag_commit, 'a1c8a8a5bf564ee5b045db07c85226be6e03355c');
  assert.equal(release.github_release.package_bytes_changed, true);
  assert.equal(release.github_release.url, `${repository}/releases/tag/${release.github_release.tag}`);
  for (const entry of downloadEntries(release)) {
    assert.equal(entry.url, `${repository}/releases/download/${release.github_release.tag}/${entry.filename}`);
    assert.deepEqual(entry.mirrors, [`https://cutroom-studio.expo.app/downloads/${entry.filename}`]);
  }
});

test('public beta retains exact automated native provenance and visible pending acceptance', () => {
  const release = JSON.parse(readFileSync(new URL('./release.json', import.meta.url), 'utf8'));
  assertPublishable(release);
  assert.equal(release.release_state,'beta');
  assert.equal(release.full_release_qualified,false);
  assert.equal(release.source_commit,'a1c8a8a5bf564ee5b045db07c85226be6e03355c');
  assert.equal(release.github_release.tag,'v2.3-beta-20261231-studio1');
  assert.equal(release.native_validation.run_id,52915790240);
  assert.equal(release.validated_pr_head,'f3f25218b1c014026d2d1bfbc24a3add1a32354a');
  assert.equal(release.native_validation.head_commit,release.validated_pr_head);
  assert.equal(release.native_validation.application_source_commit,release.source_commit);
  assert.equal(release.native_validation.transcription_run,false);
  for (const architecture of ['arm64','x64']) {
    const checks = release.native_validation.architectures[architecture];
    assert.equal(checks.status,'passed');
    assert.equal(checks.offline_checks_passed,undefined);
    for (const key of ["status", "launcher_health_and_api", "restart_persistence", "repeat_launch", "different_data_port_collision", "source_audio_and_caption_checks", "offline_ready_setup", "installed_packages_unchanged"]) assert.equal(checks.installation_checks[key],'passed');
    assert.equal(checks.installation_checks.unicode_and_spaces_path,true);
    assert.equal(checks.feature_tests_passed,361);
    assert.equal(checks.required_cases_passed,50);
    assert.equal(checks.skipped,0);
    assert.equal(checks.source_audio_and_caption_checks,'passed');
    assert.equal(checks.job_id,architecture === 'arm64' ? 163823857053 : 163823856771);
    for (const gate of ['fresh_app_install','missing_pip_recovery','restart_persistence']) assert.equal(checks[gate],'passed');
    assert.equal(checks.combined_archive_sha256,release.sha256);
  }
  assert.match(html,/Public beta\./);
  assert.match(html,/Windows requires WinGet and Microsoft Visual C\+\+ x64 runtime first\./);
  assert.match(html,/The required Visual C\+\+ runtime is not installed by the launcher\./);
  assert.equal(release.windows_fresh_install_acceptance,'not-tested');
  assert.equal(release.windows_fresh_install.result,'not_run');
  assert.equal(release.windows_fresh_install.status,'not_verified');
  assert.equal(release.windows_fresh_install.guest_report_received,false);
  assert.equal(release.windows_fresh_install.application_source_commit,release.source_commit);
  assert.equal(release.windows_fresh_install.archive_sha256,release.platforms.windows.sha256);
  assert.equal(release.windows_installed_validation,undefined,'Do not attribute historical Windows qualification to this package');
  const resourceAbort = release.historical_windows_validation.find(entry=>entry.application_source_commit==='50843dd178282cf7d55846aad7ec1d8de61aeed7');
  assert.ok(resourceAbort,'Preserve the earlier candidate resource abort without qualifying the revised package');
  assert.equal(resourceAbort.archive_sha256,'4a9fa16ad1894d9837f53f163d41ce25cf852262321ae8f727d7982ef48cb95e');
  assert.equal(resourceAbort.windows_fresh_install.result,'resource_abort');
  assert.equal(resourceAbort.windows_fresh_install.guest_report_received,true);
  assert.equal(resourceAbort.windows_fresh_install.passed_stages,7);
  assert.equal(resourceAbort.windows_fresh_install.resource_aborted_stages,1);
  assert.equal(resourceAbort.windows_fresh_install.not_run_stages,4);
  assert.equal(resourceAbort.windows_fresh_install.export_restart_persistence,'not_completed');
  assert.equal(resourceAbort.windows_fresh_install.attempt_consumed,true);
  assert.match(html,/Windows clean-install qualification for this ZIP is incomplete/);
  assert.match(html,/Hebrew accuracy and automatic speaker framing remain unfinished/);
  assert.equal(release.windows_conditional_setup,undefined,'Previous Windows results must not qualify the new downloads');
  const previous = release.historical_windows_validation.find(entry=>entry.release_tag==='v1.2-beta-20261018');
  assert.ok(previous,'Preserve the previous Windows validation as history');
  assert.match(previous.scope,/Historical only/);
  assert.equal(previous.application_source_commit,'fe35453119305a33e0890a25e627a4fa47ad353d');
  assert.equal(previous.archive_sha256,'d20f33568ebaeb702717baade8e2a76dda88cb10e81461d61cc48ec96f725aca');
  assert.notEqual(previous.application_source_commit,release.source_commit);
  assert.equal(previous.windows_fresh_install_acceptance,'failed-native-dll-check');
  assert.equal(previous.windows_fresh_install.result,'failed');
  assert.equal(previous.windows_conditional_setup.application_source_commit,previous.application_source_commit);
  assert.equal(previous.windows_conditional_setup.archive_sha256,previous.archive_sha256);
  assert.equal(previous.windows_conditional_setup.result,'isolated_guest_install_and_first_http_launch_passed_with_explicit_winget_and_msvc_prerequisites');
  assert.equal(previous.windows_conditional_setup.scoped_guest_acceptance,'passed');
  assert.equal(previous.windows_conditional_setup.full_guest_acceptance,'not-established-beyond-scoped-install-and-first-http');
  assert.deepEqual(previous.windows_conditional_setup.homepage,{status_code:200,contains_cutroom:true});
  assert.equal(previous.windows_conditional_setup.configuration.before_sha256,previous.windows_conditional_setup.configuration.after_sha256);
  for(const field of ['physical_device_acceptance','restart_acceptance','ui_acceptance']) assert.equal(previous.windows_conditional_setup[field],'pending');
  assert.deepEqual(previous.windows_conditional_setup.health.models,[]);
  const preceding = release.historical_windows_validation.find(entry=>entry.release_tag==='v1.2-beta-20261019');
  assert.ok(preceding,'Preserve the exact preceding package regression as history');
  assert.equal(preceding.application_source_commit,'7019b6423ce9d66531e933ee5cac42968f9e96e7');
  assert.equal(preceding.archive_sha256,'24fc4767c7c80547308f03484c043d58e81c2592dcfdce6288e96cd3a98ccb89');
  const regression=preceding.subsequent_exact_package_validation;
  assert.equal(regression.source_commit,preceding.application_source_commit);
  assert.equal(regression.archive_sha256,preceding.archive_sha256);
  assert.equal(regression.status,'blocked_or_failed');
  assert.equal(regression.observed_error,"Unrecognized option 'filter_complex_script'");
  assert.equal(regression.observed_ffmpeg,'Gyan.FFmpeg 9.0.2');
  assert.equal(regression.actual_results.completed_export_count,0);
  assert.match(regression.scope,/Historical regression only; does not qualify the hotfix/);
  const runtimeHelp=linksTo(region('details','install-help'),'https://aka.ms/vc14/vc_redist.x64.exe');
  assert.equal(runtimeHelp.length,1);
  assertLocalized(runtimeHelp[0]);
  assert.match(html,/Automated checks do not replace a test on your computer\./);
  assert.match(html,/Transcription and AI, physical-device installation, Finder\/Gatekeeper\/Safari/);
  assert.match(html,/representative English\/Hebrew editing and listening still need manual acceptance\./);
  assert.match(html,/confirm that both sources show the same moment before relying on synchronization/);
  assert.match(html,/an empty B track does not create camera footage/);
});

test('source and issue links remain visible without competing with download', () => {
  const source = linksTo(region('nav'), repository)[0];
  assert.ok(source);
  assert.match(source[2], /GitHub/);
  assert.match(source[2], /<img\b[^>]*src="\/assets\/github-mark\.svg"[^>]*alt=""/);
  assert.equal(linksTo(region('footer'), repository).length, 1);
  const issue = linksTo(region('footer'), `${repository}/issues/new/choose`);
  assert.equal(issue.length, 1);
  assertLocalized(issue[0]);
  assert.equal(linksTo(html, '/downloads/LICENSE').length, 1);
  for (const guide of ['USER_GUIDE_EN.md', 'USER_GUIDE_HE.md']) {
    assert.equal(linksTo(html, `/downloads/${guide}`).length, 1);
  }
});

test('language switching preserves links, images and actionable controls', () => {
  for (const element of html.matchAll(/<([a-z][\w-]*)\b([^>]*\bdata-he=["'][^"']*["'][^>]*)>([\s\S]*?)<\/\1>/gi)) {
    assert.doesNotMatch(element[3], /<a\b|<img\b|<svg\b/i, 'Translate text, not ancestors of interactive content');
  }
  assert.match(html, /<html\b[^>]*lang="en"[^>]*dir="ltr"/);
  const languageLink = linksTo(html, '?lang=he');
  assert.equal(languageLink.length, 2);
  for (const link of languageLink) {
    assert.match(link[1], /lang="he"/);
    assert.match(link[2], /[\u0590-\u05ff]/);
    assert.doesNotMatch(link[1], /aria-label=/, 'The visible language name is the accessible name');
  }
});

test('the concise introduction shows an authentic bilingual preview from the December Pro beta', () => {
  const hero = region('section', 'download');
  assert.equal([...html.matchAll(/<h1\b/g)].length, 1);
  const heading = hero.match(/<h1>([\s\S]*?)<\/h1>/)?.[1];
  assert.ok(heading);
  const lines = [...heading.matchAll(/<(?:span|em)\b([^>]*)>([^<]+)<\/(?:span|em)>/g)];
  assert.equal(lines.length, 2);
  lines.forEach(line => { assert.match(line[1], /data-he="[^"]*[\u0590-\u05ff]/); assert.match(line[2], /[A-Za-z]/); });
  const image = hero.match(/<img\b[^>]*id="editorImage"[^>]*>/)?.[0];
  assert.ok(image, 'The first section must show the editor');
  assert.match(image, /src="\/assets\/cutroom-23-edit\.png"/);
  assert.match(image, /width="1920" height="1080"/);
  assert.match(image, /alt="[^"]+"/);
  assert.match(image, /data-he-alt="[^"]*[\u0590-\u05ff]/);
  assert.match(image, /fetchpriority="high"/);
  assert.ok(region('dialog', 'imageDialog').includes('src="/assets/cutroom-23-edit.png"'), 'Enlargement preserves the original screenshot, without artwork framing');
  assert.match(hero, /Edit · 30 Dec 2026 \/ Clips · 12 Dec 2026/);
  assert.match(hero, /Actual editor with demo footage\./);
  assert.doesNotMatch(html, /src="[^"]*showcase|<table\b/);
});

test('platform download help remains readable and localized', () => {
  const setup = region('details', 'install-help');
  for (const platform of ['windows', 'mac', 'linux']) {
    assert.match(setup, new RegExp(`id="${platform}-install"[^>]*data-he="[^"]*[\\u0590-\\u05ff]`));
  }
  assert.match(setup, /Double-click START CUTROOM\.bat/);
  assert.match(setup, /START CUTROOM\.command/);
  assert.match(setup, /exactly two folders: windows and mac/);
  assert.match(setup, /macOS 15\+/);
  assert.match(setup, /Local transcription uses the CPU/);
  assert.match(setup, /not a signed Mac app/);
  assert.match(setup, /uses Python 3\.12\. If it isn't installed, Windows setup downloads a private copy/);
  assert.match(setup, /into the CUTROOM folder\./);
  assert.match(setup, /Linux: source only, with no packaged download or verified native Linux QA/);
  assert.ok(linksTo(setup, `${repository}/blob/master/docs/PLATFORMS.md`).length);
  assert.ok(linksTo(setup, `${repository}/blob/master/docs/MAC_BETA.md`).length);
});

test('optional AI and privacy information stay accessible with full guides', () => {
  const ai = region('details', 'ai-help');
  assert.match(ai, /Manual editing and export need no AI models or account/);
  assert.match(ai, /choice and consent/);
  assert.match(ai, /provider quotas and charges apply/);
  assert.ok(linksTo(ai, `${repository}/blob/master/docs/AI_CONNECTIONS.md`).length);
  assert.ok(linksTo(region('details', 'privacy-help'), '/privacy.html').length);
  for (const id of ['install-help', 'ai-help', 'privacy-help']) {
    assert.match(region('details', id), /<summary\b[^>]*data-he="[^"]*[\u0590-\u05ff]/);
  }
});

test('keyboard focus, reduced motion and screenshot enlargement remain available', () => {
  assert.match(css, /:focus-visible\s*\{[^}]*outline:\s*3px solid/);
  const reducedMotion = css.slice(css.indexOf('@media(prefers-reduced-motion:reduce)'));
  assert.match(reducedMotion, /html\s*\{scroll-behavior:auto\}/);
  assert.match(reducedMotion, /transition:none!important/);
  assert.match(reducedMotion, /animation:none!important/);
  assert.match(html, /<a\b[^>]*id="expandShot"[^>]*aria-label="[^"]+"/);
  assert.match(html, /<dialog\b[^>]*id="imageDialog"[^>]*aria-labelledby="imageDialogTitle"[^>]*aria-describedby="imageDialogHelp"/);
  assert.match(html, /<button\b[^>]*id="closeImage"/);
});

test('skip navigation, named mobile links and tab hosts retain valid accessible semantics', () => {
  assert.equal([...html.matchAll(/<main\b/g)].length, 1);
  assert.match(html, /<main\b[^>]*id="main"[^>]*tabindex="-1"/);
  assert.match(html, /<a\b[^>]*class="skip"[^>]*href="#main"/);
  assert.doesNotMatch(html, /tabindex="[1-9]\d*"/);
  const github = linksTo(region('nav'), repository)[0];
  assert.match(github[1], /aria-label="[^"]*GitHub[^"]*"/);
  assert.match(github[1], /data-he-aria="[^"]*GitHub[^"]*"/);
  assert.match(html, /class="download-action" role="group" aria-label="[^"]+"/);
  assert.doesNotMatch(html, /<article\b[^>]*class="tour-panel"/);
  assert.equal(linksTo(region('footer'), '#accessibility-help').length, 1);
  const help = region('details', 'accessibility-help');
  assert.match(help, /<summary\b[^>]*data-he="[^"]*[\u0590-\u05ff]/);
  assertLocalized(linksTo(help, `${repository}/issues/new/choose`)[0]);
});

test('theme text and dual focus colors retain readable contrast', () => {
  const tokens = Object.fromEntries([...css.matchAll(/--([a-z-]+):\s*(#[a-f0-9]{6})\b/gi)].map(match => [match[1], match[2]]));
  function luminance(hex) {
    const channels = hex.slice(1).match(/../g).map(part => {
      const value = parseInt(part, 16) / 255;
      return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
    });
    return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
  }
  function contrast(first, second) {
    const pair = [luminance(first), luminance(second)].sort((a, b) => b - a);
    return (pair[0] + 0.05) / (pair[1] + 0.05);
  }
  for (const foreground of ['text', 'dim', 'muted']) {
    for (const background of ['bg', 'panel']) {
      assert.ok(contrast(tokens[foreground], tokens[background]) >= 4.5, `${foreground} on ${background} must retain text contrast`);
    }
  }
  assert.ok(contrast(tokens.ink, tokens.cyan) >= 4.5, 'Download labels need readable contrast');
  for (const foreground of ['#183127', '#476353', '#486555']) assert.ok(contrast(foreground, '#e7eadd') >= 4.5);
  assert.ok(contrast(tokens.cyan, tokens.bg) >= 3 && contrast(tokens.bg, '#e7eadd') >= 3,
    'The two focus-ring colors must remain distinguishable on dark and light sections');
  assert.match(css, /:focus-visible\s*\{[^}]*box-shadow:/);
  assert.match(css, /@media\(forced-colors:active\)/);
});

test('the workspace tour follows the editor order and stays readable without script', () => {
  const tabs = [...html.matchAll(/<button\b[^>]*class="tour-tab"[^>]*id="tab-([a-z]+)"[^>]*aria-controls="panel-\1"[^>]*>([\s\S]*?)<\/button>/g)];
  assert.deepEqual(tabs.map(tab => tab[1]), ['home', 'clips', 'youtube', 'media', 'edit', 'layout', 'audio', 'captions', 'output', 'settings', 'projects', 'export']);
  for (const [, id, label] of tabs) {
    assert.match(label, /<span\b[^>]*data-he="[^"]*[֐-׿]/, `${id} tab needs a Hebrew label`);
    const panel = html.match(new RegExp(`<div\\b[^>]*id="panel-${id}"[^>]*>`))?.[0];
    assert.ok(panel, `Missing ${id} panel`);
    assert.match(panel, new RegExp(`aria-labelledby="tab-${id}"`));
    assert.match(panel, /role="region"/, 'Without JavaScript every named workspace remains a valid region');
    assert.doesNotMatch(panel, /\bhidden\b/, 'Panels are hidden only by the script that makes tabs usable');
  }
  assert.doesNotMatch(html, /role="tab(?:list|panel)?"/, 'Tab roles are added by script, never promised in static HTML');
  assert.match(css, /\.tour-tabs\{display:none\}/);
  assert.match(script, /setAttribute\('role', 'tablist'\)/);
  for (const key of ['ArrowLeft', 'ArrowRight', 'Home', 'End']) assert.match(script, new RegExp(`'${key}'`));
});

test('spoken clip guide links to the recorded product UI and explains review and local limits', () => {
  const guide = region('section','spoken-clips');
  assertLocalized(linksTo(region('section','download'), '#spoken-clips')[0]);
  for (const text of ['Find spoken clips', 'Review before applying', 'Apply proposal', 'Lite', 'Undo', 'תמלול מקומי', 'Last 4 seconds', 'Jump to start', 'Below target']) assert.ok(guide.includes(text));
  for (const name of ['spoken21', 'spoken21-mobile', 'review22', 'review22-mobile']) {
    const src = '/assets/' + name + '.png';
    const png = readFileSync(new URL('./public' + src, import.meta.url));
    assert.ok(guide.includes(src));
    assert.ok(guide.includes('width="' + png.readUInt32BE(16) + '" height="' + png.readUInt32BE(20) + '"'));
  }
});

test('the 2.0 captions guide links to the actual bilingual editor view and explains SRT scope', () => {
  const tour = region('section','manual-captions');
  assertLocalized(linksTo(region('section','download'), '#manual-captions')[0]);
  const src = '/assets/review20.png';
  const png = readFileSync(new URL('./public' + src, import.meta.url));
  const [link] = linksTo(tour, src);
  assert.match(link[1], /data-screenshot/);
  assert.ok(link[2].includes('width="' + png.readUInt32BE(16) + '" height="' + png.readUInt32BE(20) + '"'));
  assert.match(link[2], /alt="[^"]*[A-Za-z][^"]*" data-he-alt="[^"]*[א-ת]/);
  for (const word of ['Shift+C','Enter','Use selected range','Save SRT','Save VTT','Needs review','אין צורך בתמלול']) assert.ok(tour.includes(word));
  assert.match(region('details','update-status'), /excludes titles, styling and automatic captions/);
});

test('the 1.8 timeline tour links to the full-resolution screen and explains focus and offsets', () => {
  const tour = region('section','flow');
  assertLocalized(linksTo(region('section','download'), '#flow')[0]);
  const src = '/assets/flow18-timeline.png';
  const png = readFileSync(new URL('./public' + src, import.meta.url));
  const [link] = linksTo(tour, src);
  assert.match(link[1], /data-screenshot/);
  assert.ok(link[2].includes('width="' + png.readUInt32BE(16) + '" height="' + png.readUInt32BE(20) + '"'));
  assert.match(link[2], /alt="[^"]*[A-Za-z][^"]*" data-he-alt="[^"]*[א-ת]/);
  for (const word of ['Shift+F','Back','Center','+12f','-2s']) assert.ok(tour.includes(word));
});

test('the picture tour compares a single clip in both languages without JavaScript', () => {
  const tour = region('section', 'picture');
  const styles = readFileSync(new URL('./public/landing.css', import.meta.url), 'utf8');
  assertLocalized(linksTo(region('section', 'download'), '#picture')[0]);
  assert.match(tour, /<legend[^>]+data-he="[^"]*[א-ת]/);
  assert.equal((tour.match(/name="demo-picture"/g) || []).length, 2);
  assert.equal((tour.match(/ checked/g) || []).length, 1);
  assert.match(tour, /value="graded" checked/);
  function checkCapture(markup, name) {
    const src = `/assets/shot17-${name}.png`;
    const png = readFileSync(new URL('./public' + src, import.meta.url));
    const [link] = linksTo(markup, src);
    assert.match(link[1], /data-screenshot/);
    assert.ok(link[2].includes(`src="${src}" width="${png.readUInt32BE(16)}" height="${png.readUInt32BE(20)}"`));
    assert.match(link[2], /alt="[^"]*[A-Za-z][^"]*" data-he-alt="[^"]*[א-ת]/);
  }
  for (const [id, image] of [['original','bypass-monitor'],['graded','graded-monitor']]) {
    const label = tour.split(`value="${id}"`)[1].split('</label>')[0];
    assert.match(label, /data-he="[^"]*[א-ת]/);
    assert.ok(styles.includes(`.picture-tour:has([value="${id}"]:checked) [data-cut="${id}"]`));
    checkCapture(tour.split(`data-cut="${id}"`)[1].split('</figure>')[0], image);
  }
  checkCapture(tour, 'graded-controls');
});

test('the camera cut shows adjacent frames and both timeline positions in English and Hebrew', () => {
  const tour = region('section', 'sync');
  const styles = readFileSync(new URL('./public/landing.css', import.meta.url), 'utf8');
  assert.equal((tour.match(/name="demo-sync"/g) || []).length, 2);
  assert.equal((tour.match(/ checked/g) || []).length, 1);
  assert.match(tour, /value="before" checked/);
  for (const [id, time] of [['before','00:04:14'],['after','00:04:15']]) {
    const label = tour.split(`value="${id}"`)[1].split('</label>')[0];
    assert.ok(label.includes(`<bdi>${time}</bdi>`));
    assert.match(label, /data-he="[^"]*[א-ת]/);
    assert.ok(styles.includes(`:has([value="${id}"]:checked) [data-cut="${id}"]`));
    const view = tour.split(`data-cut="${id}"`)[1].split('</figure>')[0];
    for (const kind of ['stage','timeline']) {
      const src = `/assets/sync16-${id}-${kind}.png`;
      const png = readFileSync(new URL('./public' + src, import.meta.url));
      assert.ok(view.includes(`href="${src}" data-screenshot`));
      assert.ok(view.includes(`src="${src}" width="${png.readUInt32BE(16)}" height="${png.readUInt32BE(20)}"`));
      assert.match(view.split(`src="${src}"`)[1].split('>')[0], /data-he-alt="[^"]*[א-ת]/);
    }
  }
});

test('draft review compares the same three source lists in English and Hebrew without JavaScript', () => {
  const tour = region('section', 'compare');
  const styles = readFileSync(new URL('./public/landing.css', import.meta.url), 'utf8');
  assert.equal((tour.match(/name="demo-draft"/g) || []).length, 3);
  assert.equal((tour.match(/ checked/g) || []).length, 1);
  assert.match(tour, /value="draft" checked/);
  assert.match(tour, /<legend[^>]+data-he="[^"]*[\u0590-\u05ff]/);
  assert.match(styles, /@supports not selector\(:has\(\*\)\)[^{]*\{[^}]+\}\s*\.draft-view\s*\{display:block/);
  for (const [id, label, seconds] of [['draft','Draft','6.0'], ['removed','Left out','4.5'], ['added','New','1.0']]) {
    const choice = tour.split(`value="${id}"`)[1].split('</label>')[0];
    assert.match(choice, /data-he="[^"]*[\u0590-\u05ff]/);
    assert.ok(choice.includes(`>${label}</span><bdi>${seconds} s</bdi>`));
    assert.ok(styles.includes(`:has([value="${id}"]:checked) [data-cut="${id}"]`));
    const view = tour.split(`data-cut="${id}"`)[1].split('</figure>')[0];
    const src = `/assets/comparison-${id}.png`;
    assert.ok(view.includes(`href="${src}" data-screenshot`));
    assert.ok(view.includes(`src="${src}"`));
    assert.match(view, /data-he-alt="[^"]*[\u0590-\u05ff]/);
    assert.match(view, /<figcaption data-he="[^"]*[\u0590-\u05ff]/);
    const png = readFileSync(new URL('./public' + src, import.meta.url));
    assert.equal(png.subarray(1, 4).toString(), 'PNG');
    assert.ok(view.includes(`width="${png.readUInt32BE(16)}" height="${png.readUInt32BE(20)}"`));
  }
});

test('every gallery image links to the exact same full-resolution PNG', () => {
  const links = [...html.matchAll(/<a class="workspace-image-link"[^>]*href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/g)];
  assert.equal(links.length, 13);
  for (const [, href, contents] of links) {
    const src = contents.match(/src="([^"]+)"/)[1];
    assert.equal(src, href);
    assert.match(contents, /loading="lazy"/);
    assert.match(contents, /data-he-alt="[^"]*[\u0590-\u05ff]/);
    const bytes = readFileSync(new URL('./public' + src.split('?')[0], import.meta.url));
    assert.equal(bytes.subarray(1, 4).toString(), 'PNG');
    assert.equal(bytes.readUInt32BE(16), 1600);
    assert.ok(contents.includes(`width="${bytes.readUInt32BE(16)}"`));
    assert.equal(bytes.readUInt32BE(20), 900);
  }
  assert.match(css, /\.workspace-shot, \.shot-button img \{ aspect-ratio:auto/);
  assert.match(html, /Actual screenshots from the 28 November 2026 beta/);
});

test('sharing metadata uses the actual editor PNG without artwork', () => {
  const url = 'https://cutroom-studio.expo.app/assets/cutroom-23-edit.png';
  for (const field of ['property="og:image"', 'name="twitter:image"']) assert.ok(html.includes(`${field} content="${url}"`));
  assert.match(html, /property="og:image:type" content="image\/png"/);
  assert.match(html, /property="og:image:width" content="1920"/);
  assert.match(html, /property="og:image:height" content="1080"/);
});

test('hero keeps direct links, accurate ZIP sizes and both full-resolution captures', () => {
  const hero = region('section','download');
  const release = JSON.parse(readFileSync(new URL('./release.json',import.meta.url),'utf8'));
  for (const item of [release.platforms.windows, release.platforms.mac]) {
    const [link] = linksTo(hero,item.url);
    assert.ok(link[2].includes('ZIP · ' + (item.bytes / 1e6).toFixed(1) + ' MB'));
  }
  const captures = [...hero.matchAll(/href="(\/assets\/[^"]+\.png)" data-preview="(edit|clips)"/g)];
  assert.deepEqual(captures.map(c=>c[2]),['edit','clips']);
  for (const [,src] of captures) {
    const image = readFileSync(new URL('./public'+src,import.meta.url));
    assert.deepEqual([image.readUInt32BE(16),image.readUInt32BE(20)],[1920,1080]);
  }
  assert.ok(linksTo(hero,'#sound').length);
  assert.ok(linksTo(region('section','ai'),'#ai-help').length);
  assert.ok(region('details','previous-updates').includes('Earlier updates'));
});

test('bilingual demo controls and the original audio screenshot work without a cloud connection', () => {
  const demo = region('aside','sound');
  assert.match(html, /src="\/mix-demo\.js\?v=[^"]+" defer/);
  for (const id of ['mixDemo','mixPlay','mixTime','mixReset','mixClock','mixError']) assert.ok(demo.includes('id="'+id+'"'));
  for (const track of ['a','b','music']) {
    assert.ok(demo.includes('data-mix-track="'+track+'"'));
    assert.ok(demo.includes('data-mix-wave="'+track+'"'));
  }
  const shot = '/assets/clip-mix-14.png';
  const [image] = linksTo(demo,shot);
  assertLocalized(image);
  assert.match(image[1],/\bdata-screenshot\b/);
  assert.ok(image[2].includes('src="' + shot + '"'));
  assert.match(image[2],/\balt="[^"]*75%[^"]*50%/);
  assert.match(image[2],/data-he-alt="[^"]*[\u0590-\u05ff][^"]*75%[^"]*50%/);
  const bytes = readFileSync(new URL('./public' + shot, import.meta.url));
  const [width, height] = [bytes.readUInt32BE(16), bytes.readUInt32BE(20)];
  assert.equal(bytes.subarray(1, 4).toString(), 'PNG');
  assert.ok(height > width && image[2].includes('width="' + width + '" height="' + height + '"'));
  assert.match(region('dialog','imageDialog'), /id="imageCounter"[^>]*dir="ltr"/);
  assert.match(html, /connect-src 'none'/);
  assert.doesNotMatch(html,/\s(?:→|←|↗|↓)\s*</);
});

test('gallery has progressive enhancement, original links and keyboard controls', () => {
  assert.match(html, /<a id="expandShot" href="\/assets\/cutroom-23-edit\.png"/);
  for (const id of ['previousImage', 'nextImage', 'originalImage', 'imageCounter']) assert.ok(html.includes(`id="${id}"`));
  assert.match(script, /event.ctrlKey \|\| event.metaKey/);
  assert.match(script, /expandedImage.src = source/);
  assert.match(script, /originalImage.href = source/);
  assert.match(script, /screenshotOpener\?\.focus/);
});

test('inline styles stay out of the strict CSP', () => {
  assert.doesNotMatch(html, /\sstyle\s*=/i, 'style-src blocks inline style attributes');
  assert.doesNotMatch(html, /<style\b/i);
});
test('the footer links to a privacy notice with readable English and Hebrew sections', () => {
  const links = linksTo(region('footer'), '/privacy.html');
  assert.equal(links.length, 1);
  assertLocalized(links[0]);
  for (const [id, language, direction] of [['english', 'en', 'ltr'], ['hebrew', 'he', 'rtl']]) {
    assert.match(privacy, new RegExp(`<section id="${id}" lang="${language}" dir="${direction}"`));
    assert.equal(linksTo(privacy, `#${id}`).length, 2);
  }
  assert.doesNotMatch(privacy, /<script\b|\bhidden\b/i, 'Both languages must be readable without scripts');
  assert.equal(linksTo(privacy, '/?lang=he').length, 2);
});

test('the notice distinguishes hosting, local editing and optional cloud processing', () => {
  assert.match(privacy, /website's own code does not set or read cookies/);
  assert.match(privacy, /hosting or security providers can never use essential cookies/);
  assert.match(privacy, /IP address, requested URL, request time and browser information/);
  assert.match(privacy, /Visiting this website does not upload your recordings/);
  assert.match(privacy, /If you choose and confirm cloud AI/);
  assert.equal(linksTo(privacy, 'https://expo.dev/privacy').length, 2);
  assert.doesNotMatch(privacy, /href="[^"]*\/issues\b/i, 'Privacy requests must not be sent to public issues');
  assert.equal(linksTo(privacy, 'mailto:Vano17p@gmail.com').length, 2);
  for (const id of ['english', 'hebrew']) {
    const section = privacy.match(new RegExp(`<section id="${id}"[^>]*>([\\s\\S]*?)</section>`))?.[1];
    assert.ok(section, `Missing ${id} privacy section`);
    assert.equal(linksTo(section, 'mailto:Vano17p@gmail.com').length, 1);
  }
  assert.doesNotMatch(privacy, /No dedicated privacy email|trusted private channel/);
});

test('website resources remain local with no tracking or browser-storage APIs', () => {
  const publicRoot = new URL('./public/', import.meta.url);
  for (const filename of readdirSync(publicRoot, {recursive: true}).filter(name => /\.(?:html|css|js)$/.test(name))) {
    const source = readFileSync(new URL(filename.replaceAll('\\', '/'), publicRoot), 'utf8');
    if (filename.endsWith('.html')) {
      assert.doesNotMatch(source, /<(?:iframe|object|embed|form)\b|\b(?:srcset|ping)\s*=/i, filename);
      for (const tag of source.matchAll(/<(?:script|img|link)\b[^>]*>/gi)) {
        if (/<link\b/i.test(tag[0]) && /rel="canonical"/i.test(tag[0])) continue;
        const url = tag[0].match(/\b(?:src|href)="([^"]+)"/i)?.[1];
        assert.ok(url && (/^\/(?!\/)/.test(url) || url.startsWith('data:image/')), `Unexpected resource in ${filename}: ${tag[0]}`);
      }
    } else if (filename.endsWith('.css')) {
      assert.doesNotMatch(source, /@import\b|url\(\s*["']?(?:https?:)?\/\//i, filename);
    } else {
      assert.doesNotMatch(source, /document\s*\.\s*cookie\b|\bcookieStore\b|\blocalStorage\b|\bsessionStorage\b|\bindexedDB\b|\bsendBeacon\b|\bfetch\s*\(|\bXMLHttpRequest\b|\bWebSocket\b|\bEventSource\b|\bserviceWorker\b/, filename);
    }
  }
});

test('mobile navigation keeps section links available without script', () => {
  const menu = region('details', 'mobileNav');
  assert.match(menu, /<summary\b[^>]*id="mobileNavToggle"/);
  for (const target of ['#start', '#workspaces', '#ai', '#guide']) {
    const links = linksTo(menu, target);
    assert.equal(links.length, 1, `Missing mobile link to ${target}`);
    if (target !== "#ai") assertLocalized(links[0]);
    else assert.match(links[0][0], /data-he="AI"/);
  }
  assert.match(css, /@media\s*\(max-width:\s*767px\)[\s\S]*?\.mobile-nav\s*\{\s*display:\s*block/);
  assert.match(css, /\.mobile-nav-menu\s*\{[^}]*max-height:[^}]*overflow-y:\s*auto/);
});

test('cached pages without the mobile menu do not break site initialization', async () => {
  const {runInNewContext} = await import('node:vm');
  const block = script.slice(script.indexOf('  // Native details keeps section navigation'), script.indexOf('  // Workspace tour:'));
  assert.ok(block.includes('mobileNav'));
  assert.doesNotThrow(() => runInNewContext(block, {document:{getElementById:()=>null},window:{}}));
});

test('mobile navigation restores focus after its element is hidden on resize', async () => {
  const {runInNewContext} = await import('node:vm');
  const block = script.slice(script.indexOf('  // Native details keeps section navigation'), script.indexOf('  // Workspace tour:'));
  const listeners={}, documentListeners={}; let mediaChange, focused=false;
  const menu={open:true,addEventListener:(name,fn)=>{listeners[name]=fn;},contains:()=>false};
  const summary={focus(){}};
  const document={getElementById:id=>id==='mobileNav'?menu:summary,addEventListener:(name,fn)=>{documentListeners[name]=fn;},hasFocus:()=>true,activeElement:{}};
  const window={matchMedia:()=>({addEventListener:(name,fn)=>{mediaChange=fn;}})};
  const languageSwitch={focus:()=>{focused=true;}};
  runInNewContext(block,{document,window,languageSwitch});
  listeners.focusin();
  mediaChange({matches:false});
  assert.equal(menu.open,false);
  assert.equal(focused,true);
});

test('background animation controls stay synchronized and respect device motion settings', async () => {
  const {runInNewContext} = await import('node:vm');
  const start = script.indexOf("  const motionToggle = document.getElementById('motionToggle');");
  const end = script.indexOf('  let language = new URL(location.href)', start);
  assert.ok(start >= 0 && end > start);
  const block = script.slice(start, end);
  const createControl = () => {
    const state={textContent:''}, attributes={}, listeners={};
    return {state,attributes,listeners,disabled:false,
      querySelector:selector=>selector==='[data-motion-state]' ? state : null,
      setAttribute:(name,value)=>{attributes[name]=value;},
      addEventListener:(name,fn)=>{listeners[name]=fn;}};
  };
  const desktop=createControl(),mobile=createControl(),hero=createControl(), preference={matches:false};
  preference.addEventListener=(name,fn)=>{preference[name]=fn;};
  const document={documentElement:{dataset:{}},getElementById:id=>({motionToggle:desktop,mobileMotionToggle:mobile,heroMotionToggle:hero}[id]||null)};
  const window={matchMedia:()=>preference};
  runInNewContext("let language='he';\n"+block+'\nrenderMotion();',{document,window});
  assert.equal(document.documentElement.dataset.motion,'running');
  assert.equal(desktop.attributes['aria-pressed'],'true');
  assert.equal(mobile.state.textContent,'פעיל');
  assert.equal(hero.state.textContent,'פעיל');
  mobile.listeners.click();
  assert.equal(document.documentElement.dataset.motion,'paused');
  assert.equal(desktop.attributes['aria-pressed'],'false');
  assert.equal(mobile.state.textContent,'כבוי');
  assert.equal(hero.state.textContent,'כבוי');
  desktop.listeners.click();
  assert.equal(document.documentElement.dataset.motion,'running');
  preference.matches=true; preference.change();
  assert.equal(document.documentElement.dataset.motion,'paused');
  assert.equal(desktop.disabled,true);
  assert.equal(mobile.disabled,true);
  assert.equal(hero.disabled,true);
  assert.match(mobile.state.textContent,/הגדרות המכשיר/);
  mobile.listeners.click();
  assert.equal(document.documentElement.dataset.motion,'paused');
  preference.matches=false; preference.change();
  assert.equal(mobile.disabled,false);
  assert.equal(document.documentElement.dataset.motion,'paused');
});

test('an older cached page retains a working legacy motion control', async () => {
  const {runInNewContext} = await import('node:vm');
  const start=script.indexOf("  const motionToggle = document.getElementById('motionToggle');");
  const end=script.indexOf('  let language = new URL(location.href)',start);
  const block=script.slice(start,end), attrs={}, listeners={}, span={textContent:''}, path={d:'',setAttribute:(key,value)=>{path[key]=value;}};
  const legacy={disabled:false,setAttribute:(name,value)=>{attrs[name]=value;},
    querySelector:selector=>selector==='span'?span:selector==='path'?path:null,
    addEventListener:(name,fn)=>{listeners[name]=fn;}};
  const preference={matches:false,addEventListener(){}};
  const document={documentElement:{dataset:{}},getElementById:id=>id==='motionToggle'?legacy:null};
  runInNewContext("let language='en';\n"+block+'\nrenderMotion();',{document,window:{matchMedia:()=>preference}});
  assert.equal(attrs['aria-label'],'Pause motion');
  assert.equal(document.documentElement.dataset.motion,'running');
  listeners.click();
  assert.equal(attrs['aria-label'],'Play motion');
  assert.equal(document.documentElement.dataset.motion,'paused');
});


test('published Windows installer fix is clear in both languages', () => {
  assert.match(html,/Windows setup no longer installs Ollama automatically/);
  assert.match(html,/After opening the editor, choose AI connection, On my computer, then Get Ollama/);
  const statusTag = html.match(/<p\b[^>]*id="download-build-status"[^>]*>/i)?.[0] || '';
  const helpTag = html.match(/<p\b[^>]*id="local-help"[^>]*>/i)?.[0] || '';
  for (const tag of [statusTag, helpTag]) assert.match(tag,/data-he="[^"]*[\u0590-\u05ff][^"]*Ollama/);
});


test('preceding public release validation remains historical', () => {
  const release = JSON.parse(readFileSync(new URL('./release.json', import.meta.url),'utf8'));
  const windows = release.historical_windows_validation.find(entry=>entry.release_tag==='v1.3-beta-20261103-ui2');
  const mac = release.historical_native_validation.find(entry=>entry.release_tag==='v1.3-beta-20261103-ui2');
  assert.equal(windows?.application_source_commit,'3caa23d2119e3963c044fc3281615227b2bea8e0');
  assert.equal(windows?.archive_sha256,'04d3f59f916c9b5409ae1cdc3346f6c948093419744d51bdd80176ac6e175e99');
  assert.equal(windows?.windows_fresh_install?.status,'not_verified');
  assert.equal(mac?.source_commit,'3caa23d2119e3963c044fc3281615227b2bea8e0');
  assert.equal(mac?.native_validation?.run_id,41710068813);
});

test('screenshot dialog follows the selected original, wraps, respects modifiers and restores focus', async () => {
  const {runInNewContext} = await import('node:vm');
  const start = script.indexOf('  const screenshotLinks =');
  const end = script.indexOf('  // Native details', start);
  const element = () => ({events:{}, addEventListener(type, fn) {this.events[type] = fn;}, setAttribute() {}});
  const links = ['home', 'edit', 'settings'].map(name => ({...element(), href:`/assets/${name}.png`,
    querySelectorAll:() => [{alt:name, naturalWidth:1600, naturalHeight:900, width:400, height:225,
      getClientRects:()=>[{}], classList:{contains:()=>false}}],
    focus(){this.focused=true;}}));
  const ids = Object.fromEntries(['expandedImage', 'originalImage', 'imageCounter', 'previousImage', 'nextImage', 'closeImage'].map(id => [id, element()]));
  const dialog = {...element(), open:false, showModal(){this.open=true;}, close(){this.open=false;this.events.close();}};
  const document = {querySelectorAll:()=>links, getElementById:id=>ids[id], documentElement:{dir:'ltr'}};
  runInNewContext('let screenshotOpener = null;\n'+script.slice(start,end), {document,dialog});
  const click = (link, modifiers={}) => {
    const event={button:0, preventDefault(){this.prevented=true;}, ...modifiers}; link.events.click(event); return event;
  };
  assert.equal(click(links[1],{ctrlKey:true}).prevented,undefined);
  assert.equal(dialog.open,false);
  assert.equal(click(links[1]).prevented,true);
  assert.equal(dialog.open,true);
  assert.equal(ids.expandedImage.src,links[1].href);
  assert.equal(ids.originalImage.href,links[1].href);
  assert.equal(ids.expandedImage.width,1600);
  ids.nextImage.events.click();
  assert.equal(ids.expandedImage.alt,'settings');
  ids.nextImage.events.click();
  assert.equal(ids.expandedImage.alt,'home');
  dialog.events.keydown({key:'ArrowLeft',preventDefault(){}});
  assert.equal(ids.expandedImage.alt,'settings');
  document.documentElement.dir='rtl';
  dialog.events.keydown({key:'ArrowLeft',preventDefault(){}});
  assert.equal(ids.expandedImage.alt,'home');
  ids.closeImage.events.click();
  assert.equal(dialog.open,false);
  assert.equal(links[1].focused,true);
  click(links[0]);
  dialog.events.click({target:dialog});
  assert.equal(dialog.open,false);
  assert.equal(links[0].focused,true);
  links[2].querySelectorAll = () => [
    {getClientRects:()=>[]},
    {getClientRects:()=>[{}], classList:{contains:key=>key==='spoken-mobile'},
      src:'/assets/review22-mobile.png', alt:'mobile', naturalWidth:656, naturalHeight:332}
  ];
  click(links[2]);
  assert.equal(ids.expandedImage.src,'/assets/review22-mobile.png');
  assert.equal(ids.originalImage.href,ids.expandedImage.src);
  assert.equal(ids.expandedImage.alt,'mobile');
  assert.equal(ids.expandedImage.width,656);
});

test('archived supplemental views and undated AI setup are labeled honestly', () => {
  assert.match(html, /studio-ai-setup\.png/);
  assert.match(html, /Actual editor with demo footage/);
  for (const id of ['projects', 'export']) {
    const panel = html.slice(html.indexOf(`id="panel-${id}"`));
    assert.match(panel, /\?v=20261128-clips2/, 'Projects and export keep their documented original captures');
  }
});


test('current release discloses archival screenshots and preserves preceding Nov6, Nov7 and Nov8 provenance', () => {
  const release = JSON.parse(readFileSync(new URL('./release.json', import.meta.url),'utf8'));
  assert.ok(release.known_limitations.some(text => /[Gg]allery.*archiv/.test(text)));
  assert.equal(release.historical_native_validation.find(row=>row.release_tag==='v1.3-beta-20261106-stability1').native_validation.run_id,42291275917);
  assert.equal(release.historical_native_validation.find(row=>row.release_tag==='v1.3-beta-20261107-editor1').native_validation.run_id,42406800822);
  assert.equal(release.historical_native_validation.find(row=>row.release_tag==='v1.3-beta-20261108-studio1').native_validation.run_id,42489336008);
  assert.equal(release.historical_native_validation.find(row=>row.release_tag==='v1.3-beta-20261111-gray1').native_validation.run_id,42965402773);
  const retained = JSON.parse(readFileSync(new URL('./retained-downloads.json', import.meta.url),'utf8'));
  assert.equal(retained.length,96);
  for (const entry of retained) {
    assert.ok(new URL(entry.url).protocol==='https:');
    assert.match(entry.sha256,/^[a-f0-9]{64}$/);
    if(entry.github_url) assert.ok(entry.github_url.startsWith('https://github.com/VanoPeradze/cutroom/releases/download/'));
  }
});

// Studio navigation follows its responsive visual orientation and stays operable
// without a browser render. Pixel geometry is verified separately in a browser.
test('studio tour supports horizontal navigation, RTL and keyboard boundaries', async()=>{
 const {runInNewContext}=await import('node:vm');
 const nodes=new Map();
 const document={documentElement:{dir:'ltr'},activeElement:null,getElementById:id=>nodes.get(id),querySelectorAll:()=>[]};
 const element=(id)=>({id,attrs:{},events:{},hidden:false,tabIndex:-1,setAttribute(k,v){this.attrs[k]=v;},getAttribute(k){return this.attrs[k];},addEventListener(k,f){this.events[k]=f;},focus(){document.activeElement=this;}});
 const tabs=['home','media','edit'].map(id=>{const t=element('tab-'+id);t.attrs['aria-controls']='panel-'+id;nodes.set('panel-'+id,element('panel-'+id));return t;});
 const list=element('tour');list.querySelectorAll=()=>tabs;document.querySelector=()=>list;
 const preference={matches:true,addEventListener(k,f){this.change=f;}};
 const start=script.indexOf("  const tabList = document.querySelector('.tour-tabs');");
 const end=script.indexOf('  function revealLinkedHelp()',start);
 assert.ok(start>=0&&end>start);
 runInNewContext(script.slice(start,end),{document,window:{matchMedia:query=>{assert.equal(query,'(min-width: 1040px)');return preference;}}});
 assert.equal(list.attrs['aria-orientation'],'horizontal');assert.equal(tabs[0].attrs['aria-selected'],'true');
 const key=(key,extra={})=>{let prevented=false;list.events.keydown({key,preventDefault(){prevented=true;},...extra});return prevented;};
 tabs[0].focus();assert.equal(key('ArrowDown'),true);assert.equal(document.activeElement,tabs[1]);
 assert.equal(nodes.get('panel-home').hidden,true);assert.equal(nodes.get('panel-media').hidden,false);
 key('End');assert.equal(document.activeElement,tabs[2]);key('ArrowDown');assert.equal(document.activeElement,tabs[0]);
 document.documentElement.dir='rtl';key('ArrowLeft');assert.equal(document.activeElement,tabs[1]);key('ArrowRight');assert.equal(document.activeElement,tabs[0]);
 key('ArrowUp');assert.equal(document.activeElement,tabs[2]);
 assert.equal(key('ArrowDown',{ctrlKey:true}),false);assert.equal(document.activeElement,tabs[2]);
 assert.equal(list.attrs['aria-orientation'],'horizontal');
 tabs[1].events.click();assert.equal(tabs[1].attrs['aria-selected'],'true');assert.equal(tabs.filter(t=>t.tabIndex===0).length,1);
});

test('studio finish stays local, preserves real imagery and has bounded responsive rules',()=>{
 const finish=readFileSync(new URL('./public/studio.css',import.meta.url),'utf8');
 assert.match(html,/href="\/studio.css\?v=20261123-stylegallery1"/);
 assert.match(finish,/grid-template-columns:repeat\(6,minmax\(0,1fr\)\)/);
 assert.match(finish,/@media\(max-width:767px\)/);
 assert.match(finish,/@media\(max-width:359px\)/);
 assert.match(finish,/@media\(prefers-reduced-motion:reduce\)/);
 assert.doesNotMatch(finish,/@import|url\(['"]?https?:/);
 assert.match(html,/<span data-he="עריכת וידאו">Edit video\.<\/span>/);
 const clips = region('section','clips');
 for(const [workspace, image] of [['clips','clips'],['youtube','youtube-style'],['edit','edit']]){
   assert.match(clips,new RegExp(`data-workspace="${workspace}"[^>]*><img src="/assets/studio-${image}\\.png\\?v=20261128-clips2"`));
 }
 const landing=readFileSync(new URL('./public/landing.css',import.meta.url),'utf8');
 assert.match(html,/href="\/landing\.css\?v=20261230-tracks23"/);
 assert.doesNotMatch(landing,/@import|url\(['"]?https?:/);
 assert.match(landing,/@media\s*\(prefers-reduced-motion:\s*reduce\)/);
 assert.match(html,/Edit · 30 Dec 2026 \/ Clips · 12 Dec 2026/);
});


test('section navigation tracks visible sections without changing location or focus', async()=>{
 const {runInNewContext}=await import('node:vm');
 const sections=['start','workspaces','ai','guide','download'].map(id=>({id}));
 const links=sections.map(s=>({hash:'#'+s.id,attrs:{},setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];}}));
 let callback,options;const observed=[];
 class IntersectionObserver { constructor(cb,opts){callback=cb;options=opts;} observe(section){observed.push(section);} }
 const document={querySelectorAll:()=>links,getElementById:id=>sections.find(s=>s.id===id)};
 const start=script.indexOf('  const sectionLinks =');
 const end=script.indexOf("  if ('IntersectionObserver' in window && !motionPreference.matches)",start);
 assert.ok(start>=0&&end>start);
 runInNewContext(script.slice(start,end),{document,IntersectionObserver,window:{IntersectionObserver}});
 assert.equal(options.rootMargin,'-104px 0px -45% 0px');
 assert.equal(observed.length,5);
 callback([{target:sections[4],isIntersecting:true}]);assert.equal(links[4].attrs['aria-current'],'location');
 callback([{target:sections[4],isIntersecting:false},{target:sections[1],isIntersecting:true}]);
 assert.equal(links[4].attrs['aria-current'],undefined);assert.equal(links[1].attrs['aria-current'],'location');
 const finish=readFileSync(new URL('./public/studio.css',import.meta.url),'utf8');
 assert.match(finish,/overflow-x:clip/);
 assert.match(finish,/@media\(min-width:768px\) and \(max-width:980px\)/);
});


test('the cutting-room redesign uses locally licensed fonts and a real workflow',()=>{
 const finish=readFileSync(new URL('./public/studio.css',import.meta.url),'utf8');
 assert.match(html,/class="marketing-page cutting-room"/);
 assert.match(finish,/@font-face\{font-family:Geist/);
 assert.match(finish,/font-display:swap/);
 for(const font of ['Geist','NotoSansHebrew']) {
  assert.ok(readFileSync(new URL(`./public/assets/${font}.ttf`,import.meta.url)).length>10000);
  assert.match(readFileSync(new URL(`./public/assets/${font}-OFL.txt`,import.meta.url),'utf8'),/SIL OPEN FONT LICENSE/);
 }
 for(const workspace of ['media','edit','output']) {
  assert.match(html,new RegExp(`data-workspace="${workspace}" href="#workspaces"`));
 }
 assert.match(script,/const index = tabs.findIndex/);
 assert.match(script,/if \(index >= 0\) \{\s*selectTab\(index, false\);/);
 assert.match(script,/event\.detail === 0[\s\S]*tabs\[index\]\.focus\(\{preventScroll: true\}\)/);
 assert.match(finish,/html\[data-motion=paused\][^{}]+\.button[^{}]*\{transition:none\}/);
 assert.doesNotMatch(html, /class="hero-atmosphere"/);
});

test('screening-room surfaces and platform buttons maintain readable contrast',()=>{
 const L=hex=>hex.match(/[a-f0-9]{2}/gi).map(v=>parseInt(v,16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((v,c,i)=>v+c*[.2126,.7152,.0722][i],0);
 const ratio=(a,b)=>{const x=L(a),y=L(b);return(Math.max(x,y)+.05)/(Math.min(x,y)+.05);};
 for(const background of ['f0eee8'])for(const text of ['28282d','55565e','6d3e2b'])assert.ok(ratio(text,background)>=4.5,`${text}/${background}`);
 assert.ok(ratio('201c19','efb28d')>=4.5);
 assert.ok(ratio('f5f1e9','23262b')>=4.5);
});


test('the new editor release copy is bilingual and clearly dated', () => {
  const update = region('details','update-status');
  const note = update.match(/<p data-he="([^"]+)">Grouped editing controls,([^<]+)<\/p>/);
  assert.ok(note);
  assert.match(note[1], /[\u0590-\u05ff]/);
  for(const text of ['transcript edits','animated captions','vertical copies','FCPXML or EDL']) assert.ok(note[2].includes(text), text);
  assert.match(html,/Beta build · 31 December 2026/);
  assert.match(html,/Beta release notes - build 31 December 2026/);
  assert.match(update, /Press Shift\+P/);
  assert.match(html, /class="mix-shot" src="\/assets\/clip-mix-14\.png"/);
  assert.ok(update.includes("Sound at playhead") && update.includes("להשתיק קליפ בודד"));
  assert.match(html, /id="update-title" data-he="איך החיתוך נשמע\?">How does<br>that cut sound\?/);
  assert.ok(update.includes("לחצו על Shift+P"));
  assert.ok(update.includes("source A transcript") && update.includes("תמלול מתאים למקור A"));
});

test('published beta limitations do not imply untested workflows are verified', () => {
  const release = JSON.parse(readFileSync(new URL('./release.json',import.meta.url),'utf8'));
  assert.ok(release.known_limitations.some(text=>text.includes('Resolve import was not tested')));
  assert.ok(release.known_limitations.some(text=>text.includes('ready Ollama Story AI')));
  assert.equal(release.native_validation.transcription_run,false);
});


test('active header download keeps dark text on its copper surface',()=>{
 const finish=readFileSync(new URL('./public/studio.css',import.meta.url),'utf8');
 assert.ok(finish.includes('.site-header nav .nav-download[aria-current=location]{color:var(--ink);text-decoration:none}'));
});

test('Current Clips gallery explains manual and suggested ranges in both languages', () => {
  const clips = region('section', 'clips');
  assert.match(clips, /Add to Clips/);
  assert.match(clips, /layout you chose/);
  assert.match(clips, /בפריסה שבחרתם/);
  const panel = region('div','panel-clips');
  assert.match(html, /studio-clips\.png\?v=20261128-clips2/);
  assert.match(panel, /Manual ranges/);
});

test('2.3 shows the actual track control and explains the boundary guard in both languages', () => {
  const follow = region('section','follow-moves');
  assertLocalized(linksTo(region('section','download'), '#follow-moves')[0]);
  for (const label of ['Follow A/B moves', 'Together', 'Undo', 'לפיצול', 'split it']) assert.ok(follow.includes(label));
  const src = '/assets/cutroom-23-follow.png';
  const data = readFileSync(new URL('./public'+src,import.meta.url));
  assert.ok(follow.includes(src));
  assert.deepEqual([data.readUInt32BE(16), data.readUInt32BE(20)], [279,319]);
});
