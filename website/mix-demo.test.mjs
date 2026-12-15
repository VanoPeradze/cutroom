import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const script = readFileSync(new URL('./public/mix-demo.js', import.meta.url), 'utf8');
function element() {
  const attributes = {}, events = {};
  return {
    attributes, addEventListener(type, fn) { events[type] = fn; },
    emit(type, event) { return events[type](event); },
    setAttribute(key, value) { attributes[key] = value; },
    get pressed() { return attributes['aria-pressed']; },
    get label() { return attributes['aria-label']; },
    click() { return this.emit('click'); },
  };
}
function harness({available = true, resume, observers = true, waves = false} = {}) {
  const root = element(), play = element(), reset = element(), time = element();
  const clock = element(), error = element(), tracks = [element(), element(), element()];
  const levels = tracks.map(() => ({...element(), defaultValue:'100'}));
  const values = tracks.map(() => element());
  root.hidden = true;
  const paths = [element(), element(), element()];
  const fields = {'#mixPlay':play, '#mixReset':reset, '#mixTime':time, '#mixClock':clock, '#mixError':error};
  ['a','b','music'].forEach((name, i) => {
    fields['[data-mix-track="'+name+'"]'] = tracks[i];
    fields['[data-mix-level="'+name+'"]'] = levels[i];
    fields['[data-mix-value="'+name+'"]'] = values[i];
    if (waves) fields['[data-mix-wave="'+name+'"]'] = paths[i];
  });
  root.querySelector = key => fields[key];
  root.style = {setProperty(key, value) { this[key] = value; }};
  const document = {...element(), documentElement:{lang:'en'}, hidden:false,
    getElementById:id => id === 'mixDemo' ? root : null};
  const contexts = [], stems = [], sources = [], frames = new Map();
  let sequence = 0, language, intersection;
  class AudioContext {
    constructor() { contexts.push(this); this.currentTime = 0; this.state = resume ? 'suspended' : 'running'; }
    resume() { return resume(); }
    createBuffer(channels, length, rate) {
      assert.equal(channels, 1);
      assert.equal(length, 8 * rate);
      const data = new Float32Array(length);
      stems.push(data);
      return {getChannelData:() => data};
    }
    createGain() {
      return {connect() {}, disconnect() {}, gain:{setTargetAtTime(value, start, smoothing) {
        Object.assign(this, {value, start, smoothing});
      }}};
    }
    createBufferSource() {
      const source = {
        start(when, offset) { Object.assign(this, {when, offset}); sources.push(this); },
        stop() { this.stopped = true; },
        connect(node) { this.channel = node.gain; }, disconnect() { this.disconnected = true; },
      };
      return source;
    }
  }
  class MutationObserver { constructor(callback) { language = callback; } observe() {} }
  class IntersectionObserver { constructor(callback) { intersection = callback; } observe() {} }
  const window = {...element(), innerHeight:800, AudioContext:available ? AudioContext : undefined};
  if (observers) window.IntersectionObserver = IntersectionObserver;
  runInNewContext(script, {document, window, MutationObserver, IntersectionObserver,
    requestAnimationFrame(fn) { frames.set(++sequence, fn); return sequence; },
    cancelAnimationFrame(id) { frames.delete(id); }});
  return {root, play, reset, time, clock, error, tracks, levels, values, paths, document, window, contexts, stems, sources, frames,
    level(i, value) { levels[i].value = String(value); levels[i].emit('input'); },
    seek(value) { time.value = value; time.emit('input'); },
    advance(delta) {
      contexts[0].currentTime += delta;
      const scheduled = [...frames.values()];
      frames.clear();
      for (const callback of scheduled) callback();
    },
    lang(value) { document.documentElement.lang = value; language(); },
    inView(value) { intersection([{isIntersecting:value}]); },
    gains() { return sources.slice(-3).map(s => s.channel.value); },
  };
}

test('each lane has a localized native 0–200% fader and a matching readout', () => {
  const html = readFileSync(new URL('./public/index.html', import.meta.url), 'utf8');
  const faders = [...html.matchAll(/<input data-mix-level="([^"]+)"[^>]*>/g)];
  assert.deepEqual(faders.map(([,key]) => key), ['a','b','music']);
  const names = new Set(), hebrew = new Set();
  for (const [input,key] of faders) {
    assert.match(input, /type="range" min="0" max="200" step="1" value="100"/);
    assert.match(input, /dir="ltr"/);
    names.add(input.match(/aria-label="([^"]+ level)"/)[1]);
    hebrew.add(input.match(/data-he-aria="(עוצמת [^"]+)"/)[1]);
    assert.ok(html.includes('data-mix-value="' + key + '" dir="ltr" aria-hidden="true">100%</span>'));
  }
  assert.equal(names.size, 3);
  assert.equal(hebrew.size, 3);
});

test('lane changes ramp the active voice without seeking or unmuting a quiet part', async () => {
  const h = harness();
  h.level(0, 75); h.level(1, 50); h.level(2, 0);
  assert.equal(h.contexts.length, 0);
  assert.deepEqual(h.values.map(v => v.textContent), ['75%', '50%', '0%']);
  assert.equal(h.levels[1].attributes['aria-valuetext'], '50%, muted');
  await h.play.click(); h.advance(.25);
  assert.deepEqual(h.gains(), [.75, 0, 0]);
  h.level(2, 200); h.level(1, 35);
  assert.deepEqual(h.gains(), [.75, 0, 2]);
  assert.equal(h.sources[2].channel.start, .25);
  assert.ok(h.sources[2].channel.smoothing > 0 && h.sources[2].channel.smoothing < .02);
  h.lang('he');
  assert.equal(h.levels[1].attributes['aria-valuetext'], '35%, מושתק');
  h.tracks[1].click();
  assert.equal(h.levels[1].attributes['aria-valuetext'], '35%');
  assert.deepEqual(h.gains(), [.75, .35, 2]);
  h.tracks[0].click(); h.level(0, 18); h.tracks[0].click();
  assert.deepEqual(h.gains(), [.18, .35, 2]);
  assert.equal(h.sources.length, 3);
  assert.equal(h.clock.textContent, '00:00.25');
  assert.equal(h.frames.size, 1);
});

test('levels survive seek, pause and replay, and reset restores the original mix', async () => {
  const h = harness();
  await h.play.click();
  h.level(0, 0); h.level(1, 120); h.level(2, 44); h.tracks[1].click();
  h.seek(7);
  assert.deepEqual(h.gains(), [0, 1.2, .44]);
  await h.play.click(); h.level(2, 55); await h.play.click();
  assert.deepEqual(h.gains(), [0, 1.2, .55]);
  h.advance(1); await h.play.click();
  assert.deepEqual(h.gains(), [0, 1.2, .55]);
  h.reset.click();
  assert.equal(h.play.pressed, 'false');
  assert.deepEqual(h.values.map(v => v.textContent), ['100%', '100%', '100%']);
  assert.equal(h.levels[1].attributes['aria-valuetext'], '100%, muted');
  await h.play.click();
  assert.deepEqual(h.gains(), [1, 0, 1]);
  assert.equal(h.sources.at(-1).offset, 0);
  assert.equal(h.contexts.length, 1);
});

test('all fader combinations leave peak headroom, including during a gain ramp', async () => {
  const h = harness();
  h.tracks[1].click();
  h.levels.forEach((_, i) => h.level(i, 200));
  await h.play.click();
  assert.deepEqual(h.gains(), [2,2,2]);
  let peak = 0;
  const [a,b,c] = h.stems;
  for (let i=0; i<a.length; i++) {
    // An upper bound even when individual parts would cancel each other.
    peak = Math.max(peak, 2 * (Math.abs(a[i]) + Math.abs(b[i]) + Math.abs(c[i])));
  }
  assert.ok(peak > .1 && peak < .8, 'worst-case sample peak ' + peak);
});

test('initial paths measure the actual samples without starting an audio context', async () => {
  const h = harness({waves:true});
  assert.equal(h.root.hidden, false);
  assert.equal(h.contexts.length, 0);
  const drawn = h.paths.map(path => path.attributes.d);
  assert.equal(new Set(drawn).size, 3);
  await h.play.click();
  for (const [i, data] of h.stems.entries()) {
    const bars = [...drawn[i].matchAll(/M(\d+) ([\d.]+)V([\d.]+)/g)];
    assert.equal(bars.length, 120);
    const size = data.length / bars.length;
    for (const [index, [,x,top,bottom]] of bars.entries()) {
      assert.equal(Number(x), index * 4 + 2);
      assert.equal(Number(top) + Number(bottom), 40);
      if (!data.subarray(index*size,(index+1)*size).some(Boolean)) assert.equal(Number(top),19.5);
    }
    assert(bars.some(([, , top]) => Number(top) === 3));
  }
  h.reset.click();
  await h.play.click();
  assert.equal(h.stems.length, 3);
  assert.deepEqual(h.paths.map(path => path.attributes.d), drawn);
});

test('silent until Play, local nonempty stems at low levels, independently switchable', async () => {
  const h = harness();
  assert.deepEqual(h.tracks.map(t => t.pressed), ['true','false','true']);
  assert.equal(h.clock.textContent, '00:00.00');
  assert.equal(h.play.pressed, 'false');
  h.tracks[1].click(); h.seek(1.25);
  assert.equal(h.contexts.length, 0);
  assert.equal(h.frames.size, 0);
  await h.play.click();
  assert.equal(h.stems.length, 3);
  assert.deepEqual(h.gains(), [1,1,1]);
  assert.deepEqual(h.sources.map(s => s.offset), [1.25,1.25,1.25]);
  for (const part of h.stems) assert(part.some(x => Math.abs(x) > .03));
  assert.notDeepEqual(h.stems[0], h.stems[1]);
  for (let i=0; i<h.stems[0].length; i++) {
    const sum = h.stems[0][i] + h.stems[1][i] + h.stems[2][i];
    assert(Math.abs(sum) < .4);
  }
  for (const track of h.tracks) track.click();
  assert.deepEqual(h.gains(), [0,0,0]);
  h.advance(.75);
  assert.equal(h.clock.textContent, '00:02.00');
  assert.equal(h.root.style['--position'], '25%');
  assert.equal(h.sources.length, 3);
  assert.doesNotMatch(script, /fetch\s*\(|XMLHttpRequest|localStorage|sendBeacon|setInterval/);
});

test('pause, resume, scrub, natural end, replay and reset share one audio clock', async () => {
  const h = harness();
  await h.play.click();
  h.advance(1.125);
  await h.play.click();
  assert.equal(h.play.pressed, 'false');
  assert.equal(h.frames.size, 0);
  assert(h.sources.every(s => s.stopped && s.disconnected));
  h.advance(4);
  await h.play.click();
  assert.equal(h.sources.at(-1).offset, 1.125);
  const oldEnd = h.sources.at(-3).onended;
  h.seek(6.25);
  oldEnd();
  assert.equal(h.play.pressed, 'true');
  assert.equal(h.sources.at(-1).offset, 6.25);
  assert.equal(h.frames.size, 1);
  h.advance(1.75);
  assert.equal(h.play.label, 'Replay mix');
  assert.equal(h.root.style['--position'], '100%');
  assert.equal(h.clock.textContent, '00:08.00');
  assert.equal(h.frames.size, 0);
  await h.play.click();
  assert.equal(h.sources.at(-1).offset, 0);
  h.tracks[0].click(); h.reset.click();
  assert.deepEqual(h.tracks.map(t => t.pressed), ['true','false','true']);
  assert.equal(h.play.pressed,'false');
  assert.equal(h.root.style['--position'],'0%');
  assert.equal(h.contexts.length, 1);
  assert.equal(h.stems.length, 3);
});

test('language follows the page without resetting playback, position or focus', async () => {
  const h = harness();
  h.document.activeElement = h.time;
  await h.play.click(); h.advance(2);
  h.lang('he');
  assert.match(h.play.label, /השהיית/);
  assert.match(h.time.attributes['aria-valuetext'], /שניות/);
  assert.equal(h.time.value, '2.00');
  assert.equal(h.document.activeElement, h.time);
  h.root.emit('keydown',{key:'Escape'});
  assert.match(h.play.label, /השמעת/);
  h.lang('en');
  assert.equal(h.play.label,'Play mix');
  assert.equal(h.sources.length,3);
});

test('scrolling away, hiding the tab and page exit pause with no automatic return', async () => {
  const h = harness();
  await h.play.click(); h.advance(2); h.inView(false); h.inView(true);
  assert.equal(h.play.pressed,'false');
  assert.equal(h.frames.size,0);
  await h.play.click();
  h.document.hidden = true; h.document.emit('visibilitychange');
  h.document.hidden = false; h.document.emit('visibilitychange');
  assert.equal(h.play.pressed,'false');
  await h.play.click(); h.window.emit('pagehide');
  assert.equal(h.play.pressed,'false');
  assert(h.sources.every(s => s.stopped));
  assert.equal(h.sources.length,9);
  const fallback = harness({observers:false});
  await fallback.play.click();
  fallback.root.getBoundingClientRect = () => ({top:900, bottom:1100});
  fallback.window.emit('scroll');
  assert.equal(fallback.play.pressed,'false');
});

test('a pending audio unlock cannot start after reset or navigation, and unavailable audio is explained', async () => {
  let resolve;
  const h = harness({resume:() => new Promise(done => { resolve = done; })});
  const playing = h.play.click();
  h.reset.click(); resolve(); await playing;
  assert.equal(h.sources.length,0);
  const retry = h.play.click();
  h.inView(false); h.inView(true); resolve(); await retry;
  assert.equal(h.sources.length,0);
  assert.equal(h.contexts.length,1);
  const missing = harness({available:false});
  assert.equal(missing.error.hidden,false);
  assert.equal(missing.play.disabled,true);
  const denied = harness({resume:async () => { throw Error('blocked'); }});
  await denied.play.click();
  assert.equal(denied.play.pressed,'false');
  assert.equal(denied.error.hidden,false);
  assert.equal(denied.sources.length,0);
  assert.doesNotThrow(() => runInNewContext(script, {document:{getElementById:()=>null}}));
});
