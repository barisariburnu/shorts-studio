'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const {buildScene}=require('./faith.cjs');
const {readFileSync,readdirSync}=require('node:fs');
const {join}=require('node:path');

function fixture(){
  const hook="If you're counting bills before you even get out of bed,";
  return {
    number:1,channel:'Daybreak Prayer',visual:'sunrise',format:'prayer',verse:'Philippians 4:6',
    width:270,height:480,fps:15,duration:40,
    timeline:[
      {who:'N',kind:'hook',text:hook,st:.2,en:4.7,
       w:hook.split(' ').map((word,i)=>[word,.2+i*.38])},
      {who:'N',kind:'verse',text:'Bring your worries to God.',st:5,en:14},
      {who:'N',kind:'prayer',text:'Help me ask for help today.',st:14.25,en:36},
      {who:'N',kind:'close',text:'Amen.',st:36.2,en:39.4}
    ]
  };
}
function digest(scene,t){
  return createHash('sha256').update(scene.render(t).data()).digest('hex');
}

test('An aligned English hook leads with the concern and follows the recording',()=>{
  const job=fixture(),{lines}=buildScene(job);
  assert.equal(lines[0].text,"If you're counting bills");
  assert.equal(lines[1].times[0],job.timeline[0].w[4][1]);
  assert.equal(lines[0].start,0);
  assert.equal(lines.at(-1).stop,job.duration);
  assert.ok(lines.every((l,i)=>l.stop>l.start&&(!i||l.start===lines[i-1].stop)));
});

test('Each prepared devotional retains every word in one to four word captions',()=>{
  const dir=join(__dirname,'../channels/daybreak-prayer/episodes');
  for(const file of readdirSync(dir).filter(f=>f.endsWith('.json'))){
    const script=JSON.parse(readFileSync(join(dir,file),'utf8'));
    const job=fixture();
    const dur=40/script.lines.length;
    job.timeline=script.lines.map((l,i)=>({...l,st:i*dur+.05,en:(i+1)*dur-.05}));
    const {lines}=buildScene(job);
    assert.equal(lines.map(l=>l.text).join(' '),script.lines.map(l=>l.text).join(' ').trim().replace(/\s+/g,' '));
    assert.ok(lines.every(l=>l.text.split(' ').length<=4&&l.rows.length<=2));
    assert.ok(lines.every(l=>l.rows.every(r=>r.total<856)),file);
  }
});

test('One prayer uses ten distinct, moving illustrations and a deterministic frame seed',()=>{
  const scene=buildScene(fixture());
  const hashes=Array.from({length:10},(_,i)=>digest(scene,i*4+2));
  assert.equal(new Set(hashes).size,10);
  assert.notEqual(hashes.at(-1),digest(scene,38.1));
  assert.equal(scene.render(36).width,270);
  assert.equal(hashes[0],digest(scene,2));
  assert.notEqual(hashes[0],digest(buildScene({...fixture(),number:2}),2));
});

test('Portrait and timing checks reject wrong speakers, unsafe words and overlap',()=>{
  assert.throws(()=>buildScene({...fixture(),width:350}),/portrait/);
  for(const patch of [{who:'M'},{st:3.99},{text:'Y'.repeat(55)}]){
    const job=fixture();
    Object.assign(job.timeline[1],patch);
    assert.throws(()=>buildScene(job));
  }
});
