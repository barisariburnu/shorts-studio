'use strict';

const STYLES = new Set(['deadline', 'email', 'meeting', 'chat', 'phone', 'calendar', 'generic']);
const KINDS = new Set(['hook', 'talk', 'pause', 'tip', 'close']);

function check(condition, message) {
  if (!condition) throw new Error(message);
}

/** Build sorted, nonoverlapping scenes without changing the spoken timestamps. */
function parseJob(job) {
  const { duration, width, height, fps, timeline: lines } = job;
  check(Number.isFinite(duration) && duration >= 1 && duration <= 180, 'Invalid Short duration');
  check(Number.isInteger(fps) && fps >= 10 && fps <= 60, 'Unsupported frame rate');
  check(Number.isInteger(width) && width >= 270 && width <= 2160 &&
    Number.isInteger(height) && width * 16 === height * 9 && !(width % 2 || height % 2),
    'Canvas requires even dimensions in 9:16');
  check(typeof job.channel === 'string' && job.channel.trim(), 'Missing channel name');
  check(Number.isSafeInteger(job.number) && job.number > 0, 'Invalid episode number');
  check(STYLES.has(job.visual), 'Unknown illustration theme: ' + job.visual);
  check(Array.isArray(lines) && lines.length > 0 && lines.length <= 100, 'Invalid timeline');
  let previous = 0;
  for (const [i, l] of lines.entries()) {
    check(['N','M','Y'].includes(l.who) && KINDS.has(l.kind), 'Bad role or scene at line ' + i);
    check(Number.isFinite(l.st) && Number.isFinite(l.en) && l.st >= previous - .01 &&
      l.en > l.st && l.en <= duration + .01, 'Bad timing at line ' + i);
    check(typeof l.text === 'string' && l.text.trim() && l.text.length < 500, 'Bad text at line ' + i);
    l.text = l.text.trim().replace(/\s+/g, ' ');
    l.p ??= [];
    check(Array.isArray(l.p) && l.p.every(a => Array.isArray(a) && a.length >= 3 &&
      Number.isFinite(a[1]) && Number.isFinite(a[2]) && a[1] <= a[2]), 'Bad lip cues at line ' + i);
    const words = l.text.split(' ');
    if (!Array.isArray(l.w) || l.w.length !== words.length) {
      l.w = words.map((word,n) => [word, l.st + (l.en-l.st)*n/words.length]);
    }
    check(l.w.every((a,n) => Array.isArray(a) && Number.isFinite(a[1]) &&
      a[1] >= l.st - .08 && a[1] <= l.en + .08 && (!n || a[1] >= l.w[n-1][1])),
      'Bad word timing at line ' + i);
    const isTalk = l.kind === 'talk';
    const before = lines[i-1];
    l.cut = i > 0 && !(isTalk && before.kind === 'talk' && before.who === l.who);
    const gap = Math.max(0, l.st - previous);
    l.start = i === 0 ? 0 : l.st - Math.min(.21, gap * .55);
    l.wipe = l.cut ? Math.min(.135, .42 * gap) : 0;
    if (before) before.stop = l.start;
    previous = l.en;
  }
  lines.at(-1).stop = duration;
  let latest = -1;
  for (const l of lines) {
    if (['tip','pause'].includes(l.kind)) latest = 0;
    if (l.who === 'M' && latest === 1) latest = -1;
    if (l.who === 'Y' && latest >= 0) latest = 1;
    l.reply = latest === 1;
  }
  return lines;
}

/** Compute word wrapping once per utterance, then reuse the plan across frames. */
function makeLayout(measure) {
  function wrapWords(words, font, size, spacing, maxWidth) {
    const lines = [];
    let row = '';
    for (const word of words) {
      if (measure(word, size, font, spacing) > maxWidth) return null;
      const candidate = row ? row + ' ' + word : word;
      if (measure(candidate, size, font, spacing) <= maxWidth) row = candidate;
      else { lines.push(row); row = word; }
    }
    if (row) lines.push(row);
    if (lines.length > 1) {
      const last = lines.length - 1;
      const prevWords = lines[last-1].split(' ');
      const longer = prevWords.at(-1) + ' ' + lines[last];
      if (prevWords.length > 2 && !lines[last].includes(' ') &&
          measure(longer, size, font, spacing) <= maxWidth) {
        lines[last] = longer;
        lines[last-1] = prevWords.slice(0,-1).join(' ');
      }
    }
    return lines;
  }
  function block(text, maxWidth, maxRows, hi, lo, font='D', ls=-.034) {
    for (let size=hi; size>=lo; size-=2) {
      const rows = wrapWords(text.split(' '), font, size, ls, maxWidth);
      if (rows && rows.length <= maxRows) return {rows,size,font,ls};
    }
    throw new Error('Text cannot fit the mobile safe area: ' + text);
  }
  /** Prefer a natural clause boundary near the midpoint of a long line. */
  function split(words) {
    let best = Math.ceil(words.length/2), min = Infinity;
    for (let i=1; i<words.length; i++) {
      const delta = Math.abs(i-words.length/2);
      const score = delta - (/[?!,.:;]$/.test(words[i-1]) ? 1.65 : 0)
                          - (/^(and|or|but|if|so|which|until|before|after|when|without)$/i.test(words[i]) ? 1.24 : 0)
                          + (/^(the|an?|my|your|to|on|for|and|one|of|our|as|their)$/i.test(words[i-1]) ? 1.45 : 0);
      if (score < min) {min = score; best = i;}
    }
    return best;
  }
  function planTalk(l) {
    const pages = [];
    function fit(words, start) {
      const str = words.join(' ');
      if (words.length <= 11) {
        for (let size=88; size>=60; size-=2) {
          const rows = wrapWords(words,'D',size,-.037,753);
          if (rows && rows.length <= 3 && (size<=76 || rows.length===1)) {
            const from = start===0 ? l.start : l.w[start][1]-.025;
            pages.push({rows,size,from,start});
            return;
          }
        }
      }
      check(words.length>1, 'Unbreakable word too wide: ' + str);
      const n = split(words);
      fit(words.slice(0,n), start);
      fit(words.slice(n), start+n);
    }
    fit(l.text.split(' '),0);
    return pages;
  }
  function planNarrator(l) {
    const words = l.text.split(' ');
    const intro = l.kind === 'hook';
    const point = intro ? Math.max(l.text.lastIndexOf('. '), l.text.lastIndexOf('! '),
      l.text.lastIndexOf('? ')) : -1;
    let count = point < 0 ? 0 : l.text.slice(0,point+1).split(' ').length;
    if (count<2 || words.length-count>8 || count>8) count = split(words);
    const upper = words.slice(0,count).join(' ');
    const lower = words.slice(count).join(' ');
    const top = block(upper,875,3,116,48);
    const bottom = lower ? block(lower,765,4,92,46) : null;
    const delay = lower ? Math.min(l.w[count][1]-.18, l.start+(l.stop-l.start)*.48) : 0;
    return {top,bottom,delay,count};
  }
  return {planTalk,planNarrator};
}
module.exports = {parseJob, makeLayout, check};
