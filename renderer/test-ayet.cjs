'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {plan, reference, caption, width, pack} = require('./ayet.cjs');
const sources = require('../channels/ayetlerden-hikayeler/sources.json');

const line = (text, start, lesson = false) => ({
  words: text.split(' ').map((word, i) => [word, start + .46 * i]), lesson
});

function example() {
  return {
    ref: 'Yûsuf 12/4–5',
    lines: [
      line("Bir rüya, Hazreti Yûsuf'a ne gösterdi?", .24),
      line('Hazreti Yûsuf gördüğü rüyayı babasına anlattı.', 4),
      line('Gökyüzünde on bir yıldız vardı.', 7),
      line('Güneş ve ay da oradaydı.', 11),
      line('Rüyasında hepsi ona secde ediyordu.', 14),
      line('Babası ona rüyasını kardeşlerine anlatmamasını söyledi.', 17),
      line('Onların bir tuzak kurmalarından endişe ediyordu.', 21),
      line('Babasının sözlerinde bir uyarı vardı.', 25),
      line('Yûsuf bu sözleri babasından duydu.', 28),
      line('Bazen bir haberi hemen paylaşmak isteriz.', 33.1, true),
      line('Sen ilk önce kime danışırsın?', 37, true)
    ]
  };
}

test('The film retains every spoken word and keeps titles with names', () => {
  const job = example();
  const cues = plan(job);
  assert.equal(cues[0].start, 0);
  assert.equal(cues.at(-1).end, 1200);
  assert.deepEqual(cues[0].rows, ['Bir rüya,', 'Hz. Yûsuf’a']);
  assert.equal(cues.map(c => c.rows.join(' ')).join(' '),
    job.lines.flatMap(l => l.words.map(([w]) => w)).join(' ').replaceAll("'", '’').replaceAll('Hazreti', 'Hz.'));
  for (const [i, cue] of cues.entries()) {
    assert.ok(cue.end > cue.start);
    if (i) assert.equal(cues[i - 1].end, cue.start);
    assert.ok(cue.rows.length <= 2 && cue.rows.join(' ').split(' ').length <= 4);
    for (const [j, row] of cue.rows.entries()) {
      assert.doesNotMatch(row, /Hz\.$/u);
      assert.ok(width(row, cue.size, cue.accent === j) <= 838);
    }
  }
});

test('The source tag switches with the aligned lesson, independently of the scene', () => {
  const job = example();
  for (const time of [32.49, 34.12]) {
    job.lines[9] = line('Bugün ne için şükrettin?', time, true);
    const cues = plan(job);
    const idx = cues.findIndex(c => c.lesson);
    assert.equal(cues[idx].start, Math.round((time - .13) * 30));
    assert.ok(cues.slice(0, idx).every(c => c.label === 'YÛSUF SURESİ   ·   4–5'));
    assert.ok(cues.slice(idx).every(c => c.label === 'KISSADAN HİSSE'));
  }
});

test('Every catalog reference and title fits the actual bundled fonts', () => {
  assert.equal(reference('İbrâhîm 14/24–25'), 'İBRÂHÎM SURESİ   ·   24–25');
  assert.equal(reference('Nahl 16/69'), 'NAHL SURESİ   ·   69');
  for (const [s, a, b, name, , title] of sources) {
    const ref = name + ' ' + s + '/' + a + (a === b ? '' : '–' + b);
    const cues = plan({ref, lines: [line(title, .24), line('Bugün ne öğrendik?', 36, true)]});
    const plate = caption(cues[0]);
    assert.equal(plate.canvas.width, 1080);
    assert.equal(plate.canvas.height, 475);
    const data = plate.getImageData(0, 0, 1080, 475).data;
    const ink = (a, b) => {
      for (let i = a * 4320 + 3; i < b * 4320; i += 4) if (data[i] > 200) return true;
      return false;
    };
    assert.ok(ink(50, 342) && ink(351, 449), ref);
    assert.ok(!ink(0, 30) && !ink(450, 475), ref);
  }
});

test('Invalid timing, mixed lesson order and broken references never silently pass', () => {
  const job = example();
  assert.throws(() => reference('Unknown'), /reference/);
  assert.throws(() => plan({...job, lines: job.lines.slice(0, 3)}), /Missing lesson/);
  job.lines.at(-1).lesson = false;
  assert.throws(() => plan(job), /lesson order/);
  for (const value of [NaN, -1, 40, 0]) {
    job.lines[1].words[1][1] = value;
    assert.throws(() => plan(job), /timing/);
  }
});

test('Narration extends beyond 40 seconds through the final frame of a ninety-second film', () => {
  const lines = Array.from({length: 32}, (_, i) =>
    line('İyilik yapmak için neyi bekliyorsun bugün?', .24 + i * 2.76, i >= 27));
  const job = {duration: 90, ref: 'İbrâhîm 14/24–25', lines};
  const cues = plan(job);
  assert.ok(cues.length > 60);
  assert.equal(cues[0].start, 0);
  assert.equal(cues.at(-1).end, 2700);
  assert.equal(cues.find(c => c.lesson).start, Math.round((lines[27].words[0][1] - .13) * 30));
  assert.ok(cues.every(({start, end}, i) => start < end && (!i || cues[i - 1].end === start)));
  assert.equal(cues.flatMap(c => c.rows).join(' '), lines.flatMap(l => l.words.map(([w]) => w)).join(' '));
  assert.throws(() => plan({...job, duration: 87}), /timing/);
});

test('Duration accepts integer seconds only and defaults to forty seconds', () => {
  const job = example();
  assert.deepEqual(plan(job), plan({...job, duration: 40}));
  for (const duration of [41, 67, 89, 90]) {
    assert.equal(plan({...job, duration}).at(-1).end, duration * 30);
  }
  for (const duration of [39, 91, -1, 40.5, false, null, '90', NaN, Infinity]) {
    assert.throws(() => plan({...job, duration}), /duration/);
  }
});

test('Caption packing preserves literal pixels, transparency, gradients and repeated colors', () => {
  function check(source) {
    const encoded = pack(source, new Uint32Array(source.length + 1));
    const restored = new Uint32Array(source.length);
    let out = 0;
    for (let i = 0; i < encoded.length;) {
      const header = encoded[i++];
      const count = header & 0x7fffffff;
      assert.ok(count && out + count <= source.length);
      if (header & 0x80000000) restored.fill(encoded[i++], out, out + count);
      else {
        restored.set(encoded.subarray(i, i + count), out);
        i += count;
      }
      out += count;
    }
    assert.equal(out, source.length);
    assert.deepEqual(restored, source);
    return encoded.byteLength;
  }
  for (const pixels of [[0], [1, 2, 3], [0, 0, 0, 23, 11, 11], [1, 2, 2, 2, 1, 3, 3, 3, 1]]) {
    check(Uint32Array.from(pixels));
  }
  const plate = caption(plan(example())[0]);
  const {data} = plate.getImageData(0, 0, 1080, 475);
  assert.ok(check(new Uint32Array(data.buffer, data.byteOffset, data.byteLength / 4)) < data.byteLength / 2);
});
