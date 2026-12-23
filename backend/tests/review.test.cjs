const test = require('node:test')
const assert = require('node:assert/strict')
const vm = require('node:vm')
const fs = require('node:fs')
const path = require('node:path')
const ui = vm.createContext({URL})
for(const name of ['photos','review','postcards']){
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../../web',name+'.js'),'utf8'),ui)
}

test('Reference match and frame check keep separate ratings and a combined recommendation',()=>{
  const result={landmark_id:'a',status:'uncertain',confidence_level:'low',
    image_match:{status:'detected',confidence_level:'high',reason:'带图匹配'},review:{decision:'uncertain'},
    segments:[{frame_check:{status:'uncertain',confidence_level:'low',reason:'原帧不足'}}]}
  const job={status:'completed',metadata:{landmarks:[{id:'a',online_photos:[{}]}]},results:[result]}
  const [item]=ui.rowsFor(job)
  assert.equal(item.match.status,'detected')
  assert.equal(item.result.status,'uncertain')
  ui.esc=String
  const html=ui.decisionPanel(job,item,item.segments[0])
  assert.match(html,/参考图比对.*高置信度/s)
  assert.match(html,/仅看原帧.*低置信度/s)
  assert.match(html,/两次判断不一致/)
  assert.equal(result.review.decision,'uncertain')
})

test('Wallpaper uses a landscape original first and omits undersized or vertical images',()=>{
  const t={name:'七十二奇楼',online_photos:[{url:'https://example.org/small.jpg'}]}
  const job={provider:'qwen',metadata:{landmarks:[t]}}
  assert.equal(ui.deckFor(job)[0].name,t.name)
  assert.notEqual(ui.deckFor(job)[0].url,t.online_photos[0].url)
  assert.equal(ui.wallpaperSize({naturalWidth:2048,naturalHeight:1152}),true)
  assert.equal(ui.wallpaperSize({naturalWidth:640,naturalHeight:360}),false)
  assert.equal(ui.wallpaperSize({naturalWidth:1440,naturalHeight:1920}),false)
  assert.equal(ui.deckFor({...job,provider:'mock'}).length,0)
})

test('Small portrait recommendations outrank large title matches, independently of wallpaper size',()=>{
  const small={url:'https://example.org/portrait.jpg',width:180,height:300,recommended:true}
  const big={url:'https://example.org/landscape.jpg',width:3840,height:2160,recommended:false}
  const risk={...small,url:'https://i.pinimg.com/risk.jpg'}
  const previous={...small,url:'https://example.org/past.jpg',previous:true}
  assert.deepEqual(ui.pickPreviews([big,risk,previous,small]),[small,big])
  const target={name:'七十二奇楼',online_photos:[small,big]}
  const job={provider:'qwen',metadata:{landmarks:[target]}}
  const deck=ui.deckFor(job)
  assert.ok(deck.length>=3)
  assert.ok(deck.every(c=>c.url!==small.url&&c.url!==big.url))
  target.online_photos=[]
  assert.deepEqual(ui.deckFor(job),deck)
})
