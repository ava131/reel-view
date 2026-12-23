const test = require('node:test')
const assert = require('node:assert/strict')
const captureSample = require('../app/sample.cjs')
const initial = {duration:15100,width:720,height:1280}

function player(changes={}){
  return {isConnected:true,duration:15.115,videoWidth:720,videoHeight:1280,readyState:4,
    pause(){},...changes}
}

test('Reel metadata settling by 15 ms does not interrupt either sampling rate', async t=>{
  const oldDocument=global.document
  t.after(()=>{global.document=oldDocument})
  global.document={createElement:()=>({
    getContext:()=>({drawImage(){}}),
    toDataURL:()=>'data:image/jpeg;base64,dGVzdA=='
  })}
  for(const fps of [10,20]){
    const v=player()
    assert.equal(await captureSample(v,[500,initial,fps]),'dGVzdA==')
    assert.equal(v.currentTime,.5)
  }
})

test('a different video, a missing player or a changed aspect ratio still stops capture',async()=>{
  await assert.rejects(captureSample(player({duration:14}),[500,initial,10]),/时长/)
  await assert.rejects(captureSample(player({isConnected:false}),[500,initial,10]),/重新加载/)
  await assert.rejects(captureSample(player({videoWidth:1280}),[500,initial,10]),/比例/)
})
