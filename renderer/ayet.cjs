'use strict';
// RGBA plates for narrated 3D films. The native compositor streams RGB24.
const {createCanvas, GlobalFonts} = require('@napi-rs/canvas');
const fs = require('node:fs');
const path = require('node:path');
const lora = path.join(__dirname, 'fonts/lora');
for (const [family, file] of [
  ['Story', path.join(lora, 'Lora_700Bold.ttf')],
  ['Grace', path.join(lora, 'Lora_700Bold_Italic.ttf')],
  ['Sans', path.join(__dirname, 'fonts/inter/Inter_700Bold.ttf')]
]) {
  if (!GlobalFonts.registerFromPath(file, family)) throw Error('Missing font ' + file);
}

const W = 1080, H = 1920, Y = 1050, CH = 475, mid = 525, maxWidth = 838;
const FPS = 30;
const white = '#fff9ec', gold = '#ffda86';
const ruler = createCanvas(1, 1).getContext('2d');
const font = (size, accent) => accent ? 'italic bold ' + size + 'px Grace' : 'bold ' + size + 'px Story';
const frameOf = time => Math.max(0, Math.round((time - .13) * FPS));

/** Use Turkish uppercasing, including dotted I, and retain the exact verse range. */
function reference(ref) {
  const match = /^([\p{L}’‘' -]+) (\d{1,3})\/(\d{1,3}(?:[-–]\d{1,3})?)$/u.exec(ref);
  if (!match) throw Error('Invalid verse reference');
  return match[1].toLocaleUpperCase('tr-TR') + ' SURESİ   ·   ' + match[3].replace('-', '–');
}

/** Prefer semantic boundaries and keep an honorific with its name. */
function breakCost(left, right) {
  const l = left.toLocaleLowerCase('tr-TR'), r = right.toLocaleLowerCase('tr-TR');
  if (/^(hz\.?|hazreti)$/u.test(l)) return Infinity;
  if (/^(da|de|mı|mi|mu|mü|ile|için|gibi|kadar)[.!?,;]?$/u.test(r)) return 8;
  if (/^(razı|dua|şükür|yardım|dikkat)$/u.test(l) && /^(ol|et|eyle)/u.test(r)) return 9;
  if (/[,;:!?]$/u.test(l)) return -2;
  if (/^(bir|bu|şu|ve|ya|ama|her|o|ne|hem|sonra|en|çok|hangi|daha)$/u.test(l)) return 6;
  return 0;
}

function width(text, size, accent) {
  ruler.font = font(size, accent);
  const m = ruler.measureText(text);
  return Math.max(m.width, m.actualBoundingBoxLeft + m.actualBoundingBoxRight);
}

/** Balance the rows while giving legibility priority over filling the screen. */
function typeset(words, target, highlight) {
  let best;
  for (let split = words.length; split > 0; split--) {
    const rows = [words.slice(0, split).join(' ')];
    const single = split === words.length;
    if (!single) rows.push(words.slice(split).join(' '));
    const accent = highlight < 0 ? -1 : Math.min(highlight, rows.length - 1);
    const widths = rows.map((row, i) => width(row, target, accent === i));
    const largest = Math.max(...widths);
    let size = Math.min(target, Math.floor(target * maxWidth / largest));
    while (size >= 48 && rows.some((row, i) => width(row, size, accent === i) > maxWidth)) size--;
    if (size < 48) continue;
    const wrap = single ? 0 : 1 + 3 * Math.abs(widths[0] - widths[1]) / largest
      + .55 * breakCost(words[split - 1], words[split]);
    const cost = (target - size) * .24 + Math.max(0, 74 - size) * .6 + wrap;
    if (Number.isFinite(cost) && (!best || cost < best.cost)) best = {rows, accent, size, cost};
  }
  return best;
}

/** Find the least awkward partition of each sentence using actual narration times. */
function sentence(words, stop, index, closing) {
  const n = words.length;
  const dp = new Array(n + 1);
  dp[n] = {cost: 0, cues: []};
  for (let i = n - 1; i >= 0; i--) {
    const start = index === 0 && i === 0 ? 0 : frameOf(words[i][1]);
    for (let j = i + 1; j <= Math.min(n, i + 4); j++) {
      if (!dp[j]) continue;
      const end = j === n ? stop : frameOf(words[j][1]);
      if (end <= start) continue;
      let cut = j === n ? 0 : breakCost(words[j - 1][0], words[j][0]);
      // Keep the subject and the honored name visible together in the opening question.
      if (!index && j < n && /^(Hz\.|Hazreti)$/u.test(words[j][0])) cut += 8;
      const first = i === 0, last = j === n;
      const accent = !index || closing ? (first ? 0 : last ? 1 : -1)
        : first && index % 3 === 0 ? 0 : last && index % 3 === 2 ? 1 : -1;
      const text = words.slice(i, j).map(([w]) => w.replace(/^Hazreti$/u, 'Hz.').replaceAll("'", '’'));
      const box = typeset(text, !index || closing ? 100 : 88, accent);
      if (!box) continue;
      const timePenalty = Math.max(0, 25 - (end - start)) * .6 + Math.max(0, (end - start) - 76) * .17;
      const cost = dp[j].cost + [0, 19, 3, 0, 0][j - i] + 4 + cut + timePenalty + box.cost;
      if (Number.isFinite(cost) && (!dp[i] || cost < dp[i].cost)) {
        dp[i] = {cost, cues: [{start, end, rows: box.rows, size: box.size, accent: box.accent}, ...dp[j].cues]};
      }
    }
  }
  if (!dp[0]) throw Error('Cannot fit sentence ' + index + ' without clipping or losing words');
  return dp[0].cues;
}

function plan({lines, ref, duration = 40}) {
  if (!Number.isInteger(duration) || duration < 40 || duration > 90) throw Error('Invalid duration');
  const frames = duration * FPS;
  const title = reference(ref);
  let prev = -1, inLesson = false;
  if (!Array.isArray(lines) || !lines.length || lines[0].lesson) throw Error('Missing narrative');
  for (const {words, lesson} of lines) {
    if (typeof lesson !== 'boolean' || (inLesson && !lesson)) throw Error('Invalid lesson order');
    inLesson = lesson;
    if (!Array.isArray(words) || !words.length || words.length > 15) throw Error('Invalid sentence');
    for (const [text, time] of words) {
      if (typeof text !== 'string' || !/^\S{1,24}$/u.test(text)) throw Error('Invalid word');
      if (!Number.isFinite(time) || time < 0 || time < prev || time >= duration) throw Error('Invalid timing');
      prev = time;
    }
  }
  if (!inLesson) throw Error('Missing lesson');
  return lines.flatMap(({words, lesson}, i) => {
    const stop = i + 1 < lines.length ? frameOf(lines[i + 1].words[0][1]) : frames;
    return sentence(words, stop, i, i === lines.length - 1).map(cue =>
      ({...cue, lesson, label: lesson ? 'KISSADAN HİSSE' : title}));
  });
}

function track(c,txt,x,y,size,space,fill) {
  c.save();c.font='bold '+size+'px Sans';c.fillStyle=fill;
  const letters=Array.from(txt),w=letters.map(i=>c.measureText(i).width);
  const width=w.reduce((a,b)=>a+b,0)+space*(w.length-1);
  let p=x-width*.5;
  letters.forEach((l,i)=>{c.fillText(l,p,y);p+=w[i]+space;});
  c.restore();return width;
}
function rosette(c,x,y,r) {
  c.save();c.translate(x,y);c.strokeStyle=gold;c.lineWidth=r*.078;
  c.beginPath();
  for (let i=0;i<16;i++){const a=i*Math.PI/8,rr=i%2?r*.68:r;c.lineTo(Math.cos(a)*rr,Math.sin(a)*rr)}
  c.closePath();c.stroke();
  c.fillStyle=gold;
  for(let i=0;i<8;i++){
    c.beginPath();c.moveTo(0,-.59*r); c.quadraticCurveTo(.18*r,-.27*r,0,-.12*r);c.quadraticCurveTo(-.18*r,-.27*r,0,-.59*r);c.fill();
    c.rotate(Math.PI/4);
  }
  c.restore()
}
function wings(c,x,y,span){
  c.save(); c.translate(x,y);
  for(let i=0;i<2;i++){
    c.scale(-1,1);
    const g=c.createLinearGradient(span,0,span+98,0);
    g.addColorStop(0,'#f9d788');g.addColorStop(1,'#f9d78800');
    c.fillStyle=g;c.fillRect(span,-1,98,2);
    c.fillStyle=gold;c.beginPath();c.moveTo(span-6,0);c.lineTo(span,-5);c.lineTo(span+6,0);c.lineTo(span,5);c.fill();
  }c.restore()
}
function save(c,p) {
 const data=c.getImageData(0,0,c.canvas.width,c.canvas.height);
 fs.writeFileSync(p+'.raw',Buffer.from(data.data.buffer));
}
function plate(dir){
 const c=createCanvas(W,H).getContext('2d');
 const g=c.createLinearGradient(0,0,0,H);
 for(const [y,o] of [[0,.65],[139,.54],[260,.31],[406,.064],[512,0],[858,0],[970,.055],[1060,.24],[1150,.58],[1260,.78],[1430,.83],[1660,.76],[1920,.82]]) g.addColorStop(y/H,'rgba(4,20,24,'+o+')');
 c.fillStyle=g;c.fillRect(0,0,W,H);
 const e=c.createLinearGradient(0,0,W,0);
 for (let [p,a] of [[0,.94],[.11,.78],[.22,.19],[.31,0],[.7,0],[.82,.33],[1,.85]])e.addColorStop(p,'rgba(0,0,0,'+a+')');
 c.globalCompositeOperation='destination-out';c.fillStyle=e;c.fillRect(0,0,W,512);c.globalCompositeOperation='source-over';
 c.shadowColor='#160a00db';c.shadowBlur=12;c.shadowOffsetY=3;
 rosette(c,540,134,30);wings(c,540,134,54);
 track(c,'AYETLERDEN HİKAYELER',540,218,32,5.4,white);
 save(c,path.join(dir,'base'));
}

function caption({rows, size, accent, label}, c = createCanvas(W, CH).getContext('2d')) {
  c.clearRect(0, 0, W, CH);
  c.save();
  let y = 1263 - Y - (rows.length - 1) * size * .615 + size * .322;
  c.textAlign = 'center';
  c.lineJoin = 'round';
  c.shadowColor = 'rgba(0,3,7,.9)';
  c.shadowBlur = 16;
  c.shadowOffsetY = 6;
  for (const [i, line] of rows.entries()) {
    c.font = font(size, i === accent);
    c.fillStyle = i === accent ? gold : white;
    c.lineWidth = 3;
    c.strokeStyle = '#190f0966';
    c.strokeText(line, mid, y);
    c.fillText(line, mid, y);
    y += size * 1.23;
  }
  c.textAlign = 'left';
  c.shadowBlur = 7;
  c.shadowOffsetY = 2;
  let labelSize = 31;
  const glyphs = Array.from(label);
  while (labelSize >= 20) {
    c.font = 'bold ' + labelSize + 'px Sans';
    if (glyphs.reduce((w, l) => w + c.measureText(l).width + 3.75, 0) < 660) break;
    labelSize--;
  }
  if (labelSize < 20) throw Error('Verse reference too long');
  const w = track(c, label, mid, 1450 - Y, labelSize, 3.75, '#f6dca6');
  wings(c, mid, 1439 - Y, w * .5 + 31);
  c.restore();
  return c;
}

/**
 * Encode lossless RGBA runs for the compositor on this same host. Each native
 * uint32 header counts pixels. A set high bit means one color is repeated.
 * Empty margins, opaque text and the background compress without any resampling.
 */
function pack(pixels, output) {
  let pos = 0, used = 0, literal = 0;
  function flush() {
    if (literal === pos) return;
    output[used++] = pos - literal;
    output.set(pixels.subarray(literal, pos), used);
    used += pos - literal;
  }
  while (pos < pixels.length) {
    const color = pixels[pos];
    if (pixels[pos + 1] !== color || pixels[pos + 2] !== color) {
      pos++;
      continue;
    }
    flush();
    const start = pos;
    while (pos < pixels.length && pixels[pos] === color) pos++;
    output[used++] = 0x80000000 | (pos - start);
    output[used++] = color;
    literal = pos;
  }
  flush();
  return output.subarray(0, used);
}

function render(file) {
  const cues = plan(JSON.parse(fs.readFileSync(file, 'utf8')));
  const dir = path.join(path.dirname(file), 'captions');
  fs.mkdirSync(dir, {recursive: true});
  plate(dir);
  // Reuse the same surface and packing buffer for every cue.
  const surface = createCanvas(W, CH).getContext('2d');
  const packed = new Uint32Array(W * CH + 1);
  const table = cues.map((cue, id) => {
    const {data} = caption(cue, surface).getImageData(0, 0, W, CH);
    const pixels = new Uint32Array(data.buffer, data.byteOffset, W * CH);
    fs.writeFileSync(path.join(dir, 'cue' + id + '.rle'), pack(pixels, packed));
    return [cue.start, cue.end, id, Number(cue.lesson)].join(' ');
  });
  fs.writeFileSync(path.join(dir, 'frames.txt'), cues.at(-1).end + '\n');
  fs.writeFileSync(path.join(dir, 'captions.txt'), table.join('\n') + '\n');
}

if (require.main === module) render(process.argv[2]);
module.exports = {plan, reference, caption, width, pack};
