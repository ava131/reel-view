'use strict'

// A display-only deck. Never append these editorial images to the audit request.
const destinations=[
  {name:'七十二奇楼',location:'湖南 · 张家界',
   url:'https://ak-d.tripcdn.com/images/0EQ3f12000rm0tvd3BD85.jpg',
   alternate:'https://media.bjnews.com.cn/image/2024/02/04/5418246228301389899.jpg',
   source:'https://hn.rednet.cn/content/2022/08/30/11771479.html',
   captions:['主楼中央留出一座高约 38 米的门洞。十八栋湘西吊脚楼分列两侧，抬头能看见层层屋檐勾出的轮廓。','从广场向上望，主楼的门洞框出一片天空。远处的天门山上，也有一扇天然的石门。','夜色里，灯带沿着飞檐一层层亮起。把视线移回正中，看看主楼的门洞怎样连起两侧的吊脚楼。']},
  {name:'芙蓉镇',location:'湖南 · 湘西',
   url:'https://p9.itc.cn/images01/20211027/e1e7682e66f84566a025445a2334425f.jpeg',
   alternate:'https://ak-d.tripcdn.com/images/1mi1r224x909n58l2672D.jpg?proc=source%2Ftrip',
   source:'https://zhuanti.mct.gov.cn/dhxlsfn2022/hunan/detail/2378.html',
   captions:['在永顺县的芙蓉镇，瀑布从镇中跌落，土家吊脚楼沿着两岸高低错落。站在下游，可以同时看见屋檐与水幕。','沿着石阶往下走，古镇的屋顶渐渐升到视线之上。瀑布下方的水面，映着两岸吊脚楼的灯火。']},
  {name:'黄龙洞',location:'湖南 · 张家界',
   url:'https://5b0988e595225.cdn.sohucs.com/images/20200326/32351fd2e3584fd2bec328fa8546d06b.jpeg',
   alternate:'https://5b0988e595225.cdn.sohucs.com/c_cut%2Cx_6%2Cy_0%2Cw_3684%2Ch_2456/images/20200326/dd5526aeaf6e46dd9990dc5bc81b1a07.jpeg',
   source:'https://whhlyt.hunan.gov.cn/whhlyt/wldhjqjd/202208/t20220816_27583725.html',
   captions:['武陵源的黄龙洞里藏着一条暗河。走过旱洞，再换乘小船，沿途可以从水面仰望洞顶的钟乳石。','洞厅里的石笋从地面向上生长。其中一根细长的石笋有个响亮的名字，叫作“定海神针”。']}
]
function deckFor(job){
  if(job.provider==='mock')return []
  const cards=[]
  const add=card=>{if(!cards.some(c=>c.url===card.url))cards.push(card)}
  const extras=[]
  for(const t of job.metadata.landmarks){
    const place=destinations.find(d=>t.name.replace('72','七十二').includes(d.name)&&
      (!t.location||/湖南|湘西|张家界|武陵源|永顺/.test(t.location)))
    if(place){
      add({...place,caption:place.captions[0]})
      extras.push({...place,url:place.alternate,caption:place.captions[1]})
    }
  }
  extras.forEach(add)
  for(const p of destinations)add({...p,caption:p.captions[0]})
  return cards
}
function wallpaperSize(img){
  return img.naturalWidth>=1280 && img.naturalHeight>=720 && img.naturalWidth>=img.naturalHeight
}
function postcards(el,job){
  const cards=deckFor(job)
  const reduced=matchMedia('(prefers-reduced-motion: reduce)')
  let paused=reduced.matches,index=0,timer=0
  const failed=new Set()
  el.innerHTML=`<div class="wall">
    <div class="wallImages"></div>
    <div class="wallTop"><span>景点画册</span><small>高清画册 · 不参与审核</small></div>
    <div class="wallCopy"><div class="geo"></div><h2></h2><p></p></div>
    <div class="wallBottom"><div class="credits"></div>
    <div class="pager"><span></span><button type="button" data-step="-1" aria-label="上一张照片"><i data-i="left"></i></button>
    <button type="button" class="pause"></button>
    <button type="button" data-step="1" aria-label="下一张照片"><i data-i="right"></i></button></div></div>
  </div><div class="liveStats"></div>`
  draw(el)
  const images=new Map(),pending=new Map(),pager=$('.pager',el),pause=$('.pause',el)
  function auto(){
    clearTimeout(timer)
    if(!paused&&cards.length-failed.size>1&&el.isConnected){
      timer=setTimeout(()=>{if(el.isConnected)move(1)},8500)
    }
    pause.setAttribute('aria-label',paused?'继续轮播':'暂停轮播')
    pause.innerHTML=paused?'<i data-i="play"></i>':'<i data-i="pause"></i>'
    draw(pause)
  }
  function load(i){
    if(images.has(i))return images.get(i)
    const img=new Image()
    img.referrerPolicy='no-referrer'
    img.alt=''
    // Measure the decoded image in the browser. A small preview can still be
    // useful for the audit, but should never be stretched across the wallpaper.
    const timerId=setTimeout(skip,10000)
    pending.set(img,timerId)
    function skip(){
      clearTimeout(timerId)
      pending.delete(img)
      img.onload=img.onerror=null
      failed.add(i)
      img.remove()
      if(index===i)move(1)
      else pager.hidden=cards.length-failed.size<2
    }
    img.onload=()=>{
      clearTimeout(timerId)
      pending.delete(img)
      if(!wallpaperSize(img))return skip()
      if(index===i)reveal(img)
    }
    img.onerror=skip
    images.set(i,img)
    $('.wallImages',el).append(img)
    img.src=cards[i].url
    return img
  }
  function reveal(img){
    for(const node of images.values())node.classList.toggle('current',node===img)
    const card=cards[index]
    $('.geo',el).textContent=card.location||'景点参考'
    $('.wallCopy h2',el).textContent=card.name
    $('.wallCopy p',el).textContent=card.caption
    $('.credits',el).innerHTML=sourceLink(card,'图片来源')+
      (card.source?sourceLink({url:card.source},'景点资料'):'')
    const good=cards.filter((_,i)=>!failed.has(i))
    $('span',pager).textContent=String(good.indexOf(card)+1).padStart(2,'0')+' / '+String(good.length).padStart(2,'0')
    pager.hidden=good.length<2
  }
  function move(delta){
    if(!el.isConnected)return
    if(failed.size===cards.length){
      pager.hidden=true
      $('.wallCopy h2',el).textContent='reel-view'
      $('.wallCopy p',el).textContent='审核完成后，可以点击关键帧回看原片，逐一核对景点。'
      $('.geo',el).textContent=''
      $('.credits',el).replaceChildren()
      return
    }
    do{index=(index+delta+cards.length)%cards.length}while(failed.has(index))
    const img=load(index)
    if(img.complete&&wallpaperSize(img))reveal(img)
    let next=index
    do{next=(next+1)%cards.length}while(failed.has(next))
    load(next)
    auto()
  }
  pause.onclick=()=>{paused=!paused;auto()}
  $$('[data-step]',el).forEach(b=>b.onclick=()=>move(Number(b.dataset.step)))
  $('.wallCopy h2',el).textContent='reel-view'
  $('.wallCopy p',el).textContent='正在打开景点画册…'
  pager.hidden=true
  move(0)
  return ()=>{
    clearTimeout(timer)
    for(const [img,id] of pending){
      clearTimeout(id)
      img.onload=img.onerror=null
    }
    el.replaceChildren()
  }
}
function showProgress(el,job){
  const progress=job.progress||0,c=job.coverage
  const stage=progress===98?'单独核验证据帧':labels[job.status]
  const eta=job.stage_batches&&job.stage_eta_seconds>0?`本阶段 ${job.stage_batches.join(' / ')} 批 · 预计还需 ${job.stage_eta_seconds} 秒`:''
  const count=job.status==='capturing'&&job.capture_duration?`已读取 ${time(job.capture_ms)} / ${time(job.capture_duration)}`:
    c?`初筛 ${c.analyzed_frames} / ${c.sampled_frames} 帧 · 精查 ${c.verified_frames} 帧`:''
  el.innerHTML=`<div class="row"><h2><i data-i="focus"></i>${stage}</h2><b>${progress}%</b></div>
    <progress max="100" value="${progress}" aria-label="审核进度"></progress>
    <div class="row"><small>${esc(job.metadata.landmarks.map(t=>t.name).join('、'))} ${count?' · '+count:''}</small><small>${eta}</small></div>`
  draw(el)
}
function browseAlbum(job){
  dialog('景点画册','<div class="album"></div>',true)
  const stop=postcards($('.album'),job)
  $('#dialog').addEventListener('close',stop,{once:true})
}
