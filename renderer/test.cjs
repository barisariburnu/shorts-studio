'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {buildScene} = require('./art.cjs');

/** Build a small independent fixture. All times are absolute seconds. */
function fixture() {
  const talk = 'By Friday, I can finish the report and send a draft of the slides.';
  return {
    channel:'Inbox English', series:'Client', number:31, visual:'email',
    duration:12, width:540, height:960, fps:15,
    timeline:[
      {kind:'hook', who:'N', st:.09, en:2.5, text:'Two requests. How do you reply?'},
      {kind:'talk', who:'M', st:2.9, en:4.3, text:'We need both.'},
      {kind:'tip', who:'N', st:4.6, en:6, text:'Offer a choice.'},
      {kind:'talk', who:'Y', st:6.5, en:11.3, text:talk,
       w:talk.split(' ').map((word,i)=>[word,6.5+.31*i]), p:[['aa',7.1,7.4]]}
    ]
  };
}

function hash(scene,t) {
  return createHash('sha256').update(scene.render(t).data()).digest('hex');
}

test('Dialogue page changes follow the recorded word times and preserve all words',()=>{
  const scene=buildScene(fixture());
  const line=scene.lines.at(-1);
  assert.equal(line.reply,true);
  assert.ok(line.pages.length>1);
  assert.equal(line.pages.flatMap(p=>p.rows).join(' '),line.text);
  for (const page of line.pages) {
    assert.ok(page.rows.length<=3);
    if (page.start) assert.ok(Math.abs(page.from-line.w[page.start][1])<.04);
  }
});

test('A mouth cue changes the face only while that character is speaking',()=>{
  const job=fixture();
  const speaking=buildScene(job);
  const other=fixture();
  other.timeline.at(-1).p=[];
  const still=buildScene(other);
  assert.notEqual(hash(speaking,7.25),hash(still,7.25));
  assert.equal(hash(speaking,9),hash(still,9));
});

test('Every visual theme renders, including a full-size video frame',()=>{
  const hashes=new Set();
  for (const visual of ['email','chat','meeting','calendar','phone','generic']) {
    const scene=buildScene({...fixture(),visual});
    hashes.add(hash(scene,2));
  }
  assert.equal(hashes.size,6);
  const full=buildScene({...fixture(),width:1080,height:1920,fps:30});
  assert.equal(full.render(7.3).data().length,1080*1920*4);
});

test('Unsafe crops, impossible captions and overlapping speech are rejected',()=>{
  assert.throws(()=>buildScene({...fixture(),width:600}),/9:16/);
  const large=fixture();
  large.timeline[1].text='x'.repeat(92);
  assert.throws(()=>buildScene(large),/too wide/);
  const overlap=fixture();
  overlap.timeline[1].st=2.2;
  assert.throws(()=>buildScene(overlap),/Bad timing/);
});

