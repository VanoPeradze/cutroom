const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('web/manual-srt.js', 'utf8').replace(/^export /gm, '');
const load = (scope = {}) => vm.runInNewContext(source + '\n({manualCaptionSrt, downloadManualSrt})', scope);
const {manualCaptionSrt, downloadManualSrt} = load();
const cue = (text, start = 1, end = 2) => ({kind:'caption', text, start, end});

test('no download or browser work without enabled manual captions', () => {
  for (const rows of [[], null, undefined, [{...cue('A'),enabled:false},{...cue('title'),kind:'title'},
    {start:0,end:1,text:'Speech'},null]]) {
    assert.equal(manualCaptionSrt(rows), '');
    assert.equal(downloadManualSrt(rows, 'Empty'), false);
  }
});

test('manual and imported cues sort on edited time with stable ties and no project changes', () => {
  const rows = Object.freeze([
    cue('Later',61.7,65), {...cue('Imported'),enabled:true}, {...cue('Title'),kind:'title'},
    cue('Same start',1,1.5), cue('Second'), {...cue('Disabled'),enabled:false},
  ].map(Object.freeze));
  assert.equal(manualCaptionSrt(rows),
    '1\r\n00:00:01,000 --> 00:00:01,500\r\nSame start\r\n\r\n' +
    '2\r\n00:00:01,000 --> 00:00:02,000\r\nImported\r\n\r\n' +
    '3\r\n00:00:01,000 --> 00:00:02,000\r\nSecond\r\n\r\n' +
    '4\r\n00:01:01,700 --> 00:01:05,000\r\nLater\r\n\r\n');
});

test('cue timing matches CUTROOM millisecond rounding and carries into minutes and hours', () => {
  assert.match(manualCaptionSrt([cue('a',.0625,.1875)]), /00:00:00,062 --> 00:00:00,188/);
  assert.match(manualCaptionSrt([cue('b',59.9999,3599.9998)]), /00:01:00,000 --> 01:00:00,000/);
  assert.match(manualCaptionSrt([cue('c',360000,360000.09)]), /100:00:00,000 --> 100:00:00,090/);
});

test('Unicode remains in logical order, blank lines cannot inject another cue', () => {
  const text = 'בדיקה 1 🎵\r\n \n\nHello R&D\r1 < 2\n00:00:01,500 --> 00:00:03,000\n<i>literal</i> &lt;';
  const srt = manualCaptionSrt([cue(text)]);
  assert.equal(srt, '1\r\n00:00:01,000 --> 00:00:02,000\r\nבדיקה 1 🎵\r\nHello R&D\r\n1 < 2\r\n' +
    '00:00:01,500 --&gt; 00:00:03,000\r\n&lt;i>literal&lt;/i> &amp;lt;\r\n\r\n');
});

test('an invalid active caption fails before creating a partial file', () => {
  for (const invalid of [cue(' '),cue('x',-1,1),cue('x',1,1),cue('x',0,Infinity),cue('x','0',1),cue(null)]) {
    assert.throws(() => downloadManualSrt([cue('Good'), invalid]), /text and timing/);
  }
});

function browser(fail = false) {
  const clicks = [], removed = [], timers = [], released = [], blobs = [];
  const document = {
    body:{append(link){link.mounted=true;}},
    createElement(type) {
      assert.equal(type,'a');
      return {
        click(){assert.ok(this.mounted); clicks.push(this); if (fail) throw Error('Blocked');},
        remove(){removed.push(this);},
      };
    },
  };
  const URL = {
    createObjectURL(blob){blobs.push(blob); return 'blob:test';},
    revokeObjectURL(url){released.push(url);},
  };
  const {downloadManualSrt: download} = load({Blob,document,URL,setTimeout:fn=>timers.push(fn)});
  return {download,clicks,removed,timers,released,blobs};
}

test('browser receives a UTF-8 SRT with a safe project name and releases the object URL', async () => {
  const b = browser();
  const rows = [cue('שלום, world!')];
  assert.equal(b.download(rows, '../שלום\\test:\u202e?.mp4'), true);
  assert.equal(b.clicks[0].download, 'שלום test mp4-captions.srt');
  assert.equal(b.clicks[0].href,'blob:test');
  assert.equal(b.blobs[0].type,'application/x-subrip;charset=utf-8');
  assert.deepEqual(Buffer.from(await b.blobs[0].arrayBuffer()),Buffer.from('\ufeff'+manualCaptionSrt(rows),'utf8'));
  assert.deepEqual(b.removed,b.clicks);
  assert.deepEqual(b.released,[]);
  b.timers[0]();
  assert.deepEqual(b.released,['blob:test']);
});

test('empty and long Unicode filenames are bounded, cleanup also runs after a failed click', () => {
  const b = browser(true);
  for (const name of ['.\\/ \0', '🌎'.repeat(200)]) {
    assert.throws(()=>b.download([cue('a')], name), /Blocked/);
  }
  assert.equal(b.clicks[0].download, 'CUTROOM-captions.srt');
  assert.equal(b.clicks[1].download, '🌎'.repeat(60) + '-captions.srt');
  assert.ok(Buffer.byteLength(b.clicks[1].download) <= 255);
  assert.deepEqual(b.removed,b.clicks);
  b.timers.forEach(fn=>fn());
  assert.deepEqual(b.released,['blob:test','blob:test']);
});
