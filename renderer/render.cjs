'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { pipeline } = require('node:stream/promises');
const { once } = require('node:events');
const { createCanvas } = require('@napi-rs/canvas');

const { check } = require('./layout.cjs');

/** Save a poster late in the hook, after the second headline has settled. */
function preview(job, scene) {
  const { render, lines } = scene;
  const opening = lines[0];
  const coverAt = opening.start + .79 * (opening.stop - opening.start);
  fs.mkdirSync(path.dirname(job.cover), {recursive:true});
  fs.writeFileSync(job.cover, render(coverAt).toBuffer('image/jpeg', 95));
  if (!job.framesOnly) return;
  const stamps = lines.flatMap(l => {
    if (!l.pages) return [l.start + .79*(l.stop-l.start)];
    return l.pages.map((page, i) => (page.from + (l.pages[i+1]?.from ?? l.stop))/2);
  });
  const sheet = createCanvas(4*270, 480*Math.ceil(stamps.length/4));
  const ctx = sheet.getContext('2d');
  for (const [i,t] of stamps.entries()) {
    ctx.drawImage(render(t), (i%4)*270, Math.floor(i/4)*480, 270, 480);
  }
  const out = path.join(path.dirname(job.cover),'contact.jpg');
  check(out !== job.cover,'Do not name the cover contact.jpg');
  fs.writeFileSync(out, sheet.toBuffer('image/jpeg',93));
}

/** Feed raw pixels to FFmpeg with backpressure; publish only a complete MP4. */
async function encode(job, scene) {
  const {width, height, fps, duration} = job;
  check(typeof job.audio==='string' && fs.statSync(job.audio).isFile(), 'Expected an audio file');
  fs.mkdirSync(path.dirname(job.out),{recursive:true});
  const temp = job.out+'.'+process.pid+'.tmp.mp4';
  const args = [
    '-nostdin','-hide_banner','-loglevel','error','-y',
    '-f','rawvideo','-pixel_format','rgba','-video_size',width+'x'+height,
    '-framerate',String(fps),'-i','pipe:0','-i',path.resolve(job.audio),
    '-map','0:v:0','-map','1:a:0',
    '-vf','scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int,format=yuv420p,noise=alls=3:allf=u:all_seed=15',
    '-threads','5','-preset','veryfast','-crf','16','-c:v','libx264','-pix_fmt','yuv420p',
    '-profile:v','high','-g',String(fps*2),'-colorspace','bt709','-color_primaries','bt709',
    '-color_trc','bt709','-c:a','aac','-b:a','192k','-ar','48000','-movflags','+faststart',
    '-metadata','title='+job.channel+' / '+job.number,'-metadata:s:a:0','language=eng',
    '-t', String(duration), path.resolve(temp)
  ];
  const cmd = job.ffmpeg || process.env.FFMPEG_BIN || process.env.FFMPEG || 'ffmpeg';
  const ff = spawn(cmd,args,{stdio:['pipe','ignore','inherit'],windowsHide:true});
  async function* frames() {
    // Native canvas.data() shares the next frame's backing memory.
    for(let n=0;n<Math.round(duration*fps);n++) yield Buffer.from(scene.render(n/fps).data());
  }
  try {
    const [[code]] = await Promise.all([once(ff,'close'), pipeline(frames, ff.stdin)]);
    check(code===0,'FFmpeg exited with status '+code);
    fs.renameSync(temp, job.out);
  } finally {
    if (ff.exitCode===null) ff.kill();
    fs.rmSync(temp,{force:true});
  }
}

async function main() {
  const file=process.argv[2];
  check(file, 'Usage: node renderer/render.cjs path/to/job.json');
  const job=JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,''));
  const renderer=job.format==='prayer'?require('./faith.cjs'):require('./art.cjs');
  const scene=renderer.buildScene(job);
  preview(job,scene);
  if(!job.framesOnly) await encode(job,scene);
}

main().catch(error => {console.error('Render failed:', error.message); process.exitCode=1;});

