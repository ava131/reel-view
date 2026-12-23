'use strict'

const confidenceNames={high:'高置信度',medium:'中置信度',low:'低置信度'}
const manualNames={detected:'确认出现',not_detected:'未发现',uncertain:'暂无法判断'}
const verdictNames={detected:'检测到',not_detected:'未检测到',uncertain:'无法确认'}
const frameTime=id=>time(Number(id.slice(2)))
const durationLabel=seg=>time(seg.start_ms)+(seg.end_ms===seg.start_ms?'':' – '+time(seg.end_ms))
function signal(level){
  return confidenceNames[level]?`<span class="confidence ${level}"><i aria-hidden="true"><b></b><b></b><b></b></i>${confidenceNames[level]}</span>`:''
}
function rowsFor(job){
  return job.metadata.landmarks.map(target=>{
    const raw=job.results?.find(r=>r.landmark_id===target.id)
    const independent=job.independent_review?.results.find(r=>r.landmark_id===target.id)
    const result=independent||raw
    const match=result?.image_match||result
    const segments=result?.segments||[]
    const photos=target.online_photos||[]
    return {target,raw,result,independent,match,segments,photos}
  })
}
function reasonText(reason){
  return esc(reason||'').replace(/f_(\d{7,})/g,(_,ms)=>time(Number(ms)))
}
function reasoning(label,judgment,reason){
  return `<section class="reason">
    <div class="reasonHead"><strong>${esc(label)}</strong>
    <span>${verdictNames[judgment.status]}</span>${signal(judgment.confidence_level)}</div>
    <p>${reasonText(reason)}</p><button class="expand" aria-expanded="false" hidden>展开理由</button></section>`
}
function decisionPanel(job,item,segment){
  const {target,result,match,independent,photos}=item
  if(!result||(!independent&&job.status==='failed'))return '<div class="notice">本次分析未获得有效判断。</div>'
  const hasRef=photos.length||target.reference_ids?.length
  const label=independent?job.independent_review.author+' 画面复核':hasRef?'参考图比对':'视频分析'
  const check=segment?.frame_check
  const first=segment?.reason||match.reason
  const conflict=check&&check.status!==match.status
  const warning=!hasRef&&/参考图/.test(first)?'<div class="notice">未提供参考图，请忽略模型提到的参考图内容。</div>':''
  return `<div class="analysisHead"><h2><i data-i="spark"></i>${independent?'独立判断':'模型判断'}</h2>
    <small>${independent?esc(job.independent_review.author):esc(job.model)}</small></div>
    ${warning}
    <div class="opinions">${reasoning(label,match,first)}
      ${check?reasoning('仅看原帧',check,check.reason):''}
    </div>
    ${result.image_match&&!check?'<div class="notice">此片段未完成原帧核验。</div>':''}
    ${!result.image_match&&result.reason!==first?`<details class="further"><summary>综合判断依据</summary>${reasonText(result.reason)}</details>`:''}
    <div class="recommendation ${conflict?'disagree':''}">
      <i data-i="${conflict?'alert':'shield'}"></i><strong>综合建议</strong>
      ${conflict?'两次判断不一致，请人工核对本片段。':result.status==='detected'?'发现匹配画面，请核对后确认。':result.status==='not_detected'?'采样中未检测到，短镜头仍可能漏检。':segment?'证据不足，请核对候选片段。':'未定位到可靠片段，请结合视频复核。'}
    </div>`
}
function gallery(job,item,segment){
  const {target,photos}=item
  const frames=segment?.evidence_frame_ids||[]
  const local=target.reference_ids?.length||0
  const src=id=>'/api/v1/jobs/'+job.job_id+'/evidence/'+id
  const remote=(p,i)=>`<div class="reference" ${i?'hidden':''}>
    <button data-photo="${i}" title="${esc(p.title)}" aria-label="放大参考图 ${local+i+1}">
      <img src="${esc(p.url)}" referrerpolicy="no-referrer" alt="${esc(target.name)}参考图 ${local+i+1}">
      <span>图 ${local+i+1}${hasPhotoRisk(job)&&fragilePhoto(p)?' · 读取风险':''}</span></button>${sourceLink(p)}</div>`
  const switcher=photos.length>1?`<div class="photoChoices">${photos.map((p,i)=>`<button data-pick="${i}" aria-pressed="${!i}" aria-label="查看参考图 ${local+i+1}" title="${esc(p.title)}">
    <img src="${esc(p.url)}" alt="" referrerpolicy="no-referrer"><span>${local+i+1}</span></button>`).join('')}</div>`:''
  return `<div class="gallery">
    <section><div class="galleryHead"><h3><i data-i="film"></i>视频关键帧</h3>
      ${segment?`<button class="cue" data-ms="${segment.start_ms}" data-end="${segment.end_ms}" title="回放此片段"><i data-i="play"></i>${durationLabel(segment)}</button>`:''}</div>
      <div class="frames">${frames.map((id,i)=>`<button data-shot="${i}" aria-label="放大关键帧 ${frameTime(id)}"><img src="${src(id)}" alt="视频关键帧 ${frameTime(id)}"><span>${frameTime(id)}</span></button>`).join('')||
      '<div class="void"><i data-i="focus"></i>暂无可定位的关键帧</div>'}</div>
    </section>
    <section><div class="galleryHead"><h3><i data-i="globe"></i>网络参考图</h3>
      ${frames.length&&photos.length?'<button data-shot="0" class="zoom" title="放大对照" aria-label="放大对照"><i data-i="zoom"></i></button>':''}</div>
      <div class="photoRail">${switcher}${photos.map(remote).join('')||
      `<div class="void"><i data-i="image"></i>${local?'已用 '+local+' 张本地参考图':'未添加网络参考图'}
      ${job.provider==='qwen'&&job.media.format?'<button class="link" data-compare>补图复审</button>':''}</div>`}</div>
    </section></div>`
}
function mediaErrors(root){
  root.querySelectorAll('img').forEach(img=>{
    const fail=()=>{
      img.hidden=true
      const p=img.parentNode
      if(!p.querySelector('.unavailable')){
        const msg=document.createElement('small')
        msg.className='unavailable'
        msg.textContent='图片暂不可用'
        p.append(msg)
      }
    }
    img.onerror=fail
    if(img.complete&&!img.naturalWidth)fail()
  })
}
function inspectImages(job,item,segment,shot,photo){
  const frames=segment?.evidence_frame_ids||[], refs=item.photos
  const local=item.target.reference_ids?.length||0
  dialog(item.target.name+' · 放大对照','<div class="inspect"></div>',true)
  const box=$('.inspect')
  function arrows(group,index,count){
    if(count<2)return ''
    return `<div class="arrows"><button data-${group}="-1" aria-label="上一张${group==='frame'?'关键帧':'参考图'}"><i data-i="left"></i></button>${index+1} / ${count}<button data-${group}="1" aria-label="下一张${group==='frame'?'关键帧':'参考图'}"><i data-i="right"></i></button></div>`
  }
  function display(){
    const fid=frames[shot], ref=refs[photo]
    box.innerHTML=(fid?`<section><div class="row"><strong>视频关键帧 · ${frameTime(fid)}</strong>${arrows('frame',shot,frames.length)}</div>
      <div class="view"><img alt="视频关键帧" src="/api/v1/jobs/${job.job_id}/evidence/${fid}"></div></section>`:'')+
      (ref?`<section><div class="row"><strong>网络参考图 ${local+photo+1}</strong>${arrows('ref',photo,refs.length)}</div>
      <div class="view"><img alt="网络参考图" referrerpolicy="no-referrer" src="${esc(ref.url)}"></div>
      ${sourceLink(ref,esc(ref.title||new URL(ref.url).hostname))}</section>`:'')
    draw(box)
    mediaErrors(box)
  }
  box.onclick=e=>{
    const btn=e.target.closest('button')
    if(!btn)return
    if(btn.dataset.frame)shot=(shot+Number(btn.dataset.frame)+frames.length)%frames.length
    if(btn.dataset.ref)photo=(photo+Number(btn.dataset.ref)+refs.length)%refs.length
    display()
    $(btn.dataset.frame?`[data-frame="${btn.dataset.frame}"]`:`[data-ref="${btn.dataset.ref}"]`,box)?.focus()
  }
  display()
}
function stats(job){
  const c=job.coverage,u=job.usage,m=job.media
  const rows=[
    ['任务名称',job.filename],['创建时间',date(job.created_at)],['识别模型',job.model],
    ['视频规格',m.format?`${m.width} × ${m.height} · ${time(m.duration_ms)}`:'未读取'],
    ['采样频率',job.metadata.sampling_fps+' FPS'],
    ['采样覆盖',c?`${c.analyzed_frames} / ${c.sampled_frames} 帧，精查 ${c.verified_frames} 帧`:'—'],
    ['分析耗时',job.elapsed_seconds!=null?job.elapsed_seconds+' 秒':'—'],
    ['模型请求',u?u.calls+' 次':'—'],['输入 / 输出',u?`${u.input_tokens} / ${u.output_tokens} tokens`:'—']
  ]
  if(u?.estimated_usd!=null)rows.push(['估算费用','$'+u.estimated_usd.toFixed(4)])
  if(c?.missing_intervals?.length)rows.push(['采样不足',c.missing_intervals.map(([a,b])=>time(a)+' – '+time(b)).join('、')])
  if(job.metadata.source_url)rows.push(['来源',job.metadata.source_url])
  if(job.independent_review)rows.push(['独立复核',job.independent_review.author+' · '+job.independent_review.count+' 帧'])
  dialog('任务详情',`<dl class="metrics">${rows.map(([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl>
    ${m.comparison_of?`<a class="link" href="#${m.comparison_of}">查看上次审核</a>`:''}
    ${active(job)?'':`<div class="deleteRow"><button class="danger" id="delete"><i data-i="trash"></i>删除任务</button></div>`}`)
  draw($('#content'))
  const del=$('#delete')
  if(del)del.onclick=async()=>{
    if(!confirm('删除本地任务、视频、参考图、证据和复核记录？此操作无法撤销。'))return
    try{await api('/jobs/'+job.job_id,'DELETE');$('#dialog').close();location.hash='history'}
    catch(e){$('#dialog').close();notify(e.message)}
  }
}
function manualReview(item,save){
  const rev=item.raw.review
  dialog('人工复核 · '+item.target.name,`<form id="reviewForm">
    <p class="sub">人工结论单独保存，模型判断和原始证据会保留。</p>
    <fieldset><legend>复核结论</legend><div class="decisions">
    ${Object.entries(manualNames).map(([key,name])=>`<label><input type="radio" name="decision" required value="${key}" ${rev?.decision===key?'checked':''}><span>${name}</span></label>`).join('')}</div></fieldset>
    <label class="field">备注 <span>（选填）</span><textarea maxlength="1000" placeholder="记录你看到的特征或判断依据">${esc(rev?.note)}</textarea></label>
    <div class="row"><small role="alert"></small><button class="primary">保存复核</button></div></form>`)
  const form=$('#reviewForm')
  form.onsubmit=async e=>{
    e.preventDefault()
    $('button',form).disabled=true
    try{
      await save({landmark_id:item.target.id,decision:form.elements.decision.value,note:$('textarea',form).value})
      if(form.isConnected)$('#dialog').close()
      notify('已保存人工复核')
    }catch(err){$('button',form).disabled=false;$('[role=alert]',form).textContent=err.message}
  }
}
function previewSegment(player,start,end){
  player.pause()
  player.currentTime=start/1000
  player.scrollIntoView({block:'nearest'})
  // Give a single-frame candidate enough viewing time to be useful.
  const stopAt=Math.max(end,start+400)/1000
  let handle
  const tick=()=>{
    if(player.currentTime>=stopAt){
      player.pause()
      player.currentTime=stopAt
    }else if(!player.paused&&player.isConnected)handle=requestAnimationFrame(tick)
  }
  const stop=()=>cancelAnimationFrame(handle)
  player.addEventListener('pause',stop,{once:true})
  return player.play().then(tick)
}
function showDesk(job,root,path){
  const rows=rowsFor(job), player=$('video',root)
  let current=0,part=0
  const desk=$('.desk',root)
  const reviewCount=()=>rows.filter(item=>item.raw?.review).length
  function overview(){
    dialog('景点总览',`<div class="row"><small>点击景点进入辅助审核</small><small>已复核 ${reviewCount()} / ${rows.length}</small></div>
    <div class="allRows"><div><span>景点</span><span>模型判断</span><span>综合建议</span><span>人工复核</span></div>
    ${rows.map(({target,match,result,raw,independent},i)=>`<button data-index="${i}">
      <strong>${esc(target.name)}</strong>
      <span>${job.status==='failed'&&!independent?'暂无判断':verdictNames[match.status]}${signal(match.confidence_level)}</span>
      <span>${labels[result.status]}</span><span>${manualNames[raw.review?.decision]||'未复核'}</span></button>`).join('')}</div>`,true)
    $('.allRows').onclick=e=>{
      const btn=e.target.closest('button')
      if(btn){$('#dialog').close();choose(Number(btn.dataset.index))}
    }
  }
  function choose(index){
    current=index
    part=Math.max(0,rows[index].segments.findIndex(s=>s.frame_check?.status==='detected'))
    render(true)
  }
  function render(seek=false){
    const item=rows[current],{target,segments,raw,result,independent}=item,seg=segments[part],rev=raw?.review
    const tabs=rows.map(({target,match,raw,independent},i)=>`<button data-index="${i}" aria-pressed="${i===current}">
      <span>${String(i+1).padStart(2,'0')}</span>${esc(target.name)}${raw?.review?'<i data-i="check"></i>':''}</button>`).join('')
    const segmentPicker=segments.length>1?`<select id="clip" aria-label="选择候选片段">${segments.map((s,i)=>`<option value="${i}" ${part===i?'selected':''}>片段 ${i+1} · ${durationLabel(s)}</option>`).join('')}</select>`:''
    desk.innerHTML=`<div class="categories"><div class="places" aria-label="目标景点">${tabs}</div>
      <button class="all" id="overview"><i data-i="stack"></i>总览</button></div>
      <div class="case">
        <div class="row caseTitle"><div><h2>${esc(target.name)}</h2>
          ${target.location?`<small><i data-i="pin"></i>${esc(target.location)}</small>`:''}</div>
          ${segmentPicker}
          ${badge(result.status)}</div>
        ${gallery(job,item,seg)}
        ${decisionPanel(job,item,seg)}
      </div>
      <div class="row human"><div><strong>${rev?'人工复核 · '+manualNames[rev.decision]:'人工复核'}</strong>
        <small>${rev?date(rev.reviewed_at):'已完成 '+reviewCount()+' / '+rows.length+' 个景点'}</small></div>
        <div class="actions"><button id="manual" class="primary"><i data-i="edit"></i>${rev?'修改结论':'填写结论'}</button>
        ${rows.length>1?'<button id="next" class="secondary">'+(current===rows.length-1?'第一个':'下一景点')+'<i data-i="right"></i></button>':''}</div></div>
      ${rev?.note?`<div class="savedNote">${esc(rev.note)}</div>`:''}`
    draw(desk)
    mediaErrors(desk)
    const strip=$('.places',desk),chosen=$('[aria-pressed=true]',strip)
    strip.scrollLeft=chosen.offsetLeft-(strip.clientWidth-chosen.offsetWidth)/2
    $$('.reason',desk).forEach(section=>{
      const p=$('p',section),button=$('button',section)
      const adjust=()=>{button.hidden=!p.classList.contains('full')&&p.scrollHeight<=p.clientHeight+1}
      adjust()
      const observer=new ResizeObserver(adjust)
      observer.observe(p)
      button.onclick=()=>{
        const expanded=p.classList.toggle('full')
        button.textContent=expanded?'收起理由':'展开理由'
        button.setAttribute('aria-expanded',String(expanded))
      }
    })
    if($('#clip',desk))$('#clip',desk).onchange=e=>{part=Number(e.target.value);render(true)}
    if(player&&seek){
      player.pause()
      player.currentTime=(seg?.start_ms||0)/1000
    }
    const locator=$('#locator',root)
    if(locator){
      locator.innerHTML=seg?`<button data-ms="${seg.start_ms}" data-end="${seg.end_ms}"><i data-i="play"></i>回放片段 <b>${durationLabel(seg)}</b></button>`:'<small>未定位到片段，可播放完整视频</small>'
      draw(locator)
    }
  }
  desk.onclick=e=>{
    const btn=e.target.closest('button')
    if(!btn)return
    const item=rows[current]
    if(btn.dataset.index!==undefined)choose(Number(btn.dataset.index))
    if(btn.id==='overview')overview()
    if(btn.id==='next'){choose((current+1)%rows.length);desk.scrollIntoView({block:'nearest'})}
    if(btn.dataset.pick!==undefined){
      $$('[data-pick]',desk).forEach(b=>b.setAttribute('aria-pressed',String(b===btn)))
      $$('.reference',desk).forEach((card,i)=>card.hidden=i!==Number(btn.dataset.pick))
    }
    if(btn.dataset.shot!==undefined||btn.dataset.photo!==undefined){
      player?.pause()
      const selected=$('[data-pick][aria-pressed=true]',desk)
      inspectImages(job,item,item.segments[part],Number(btn.dataset.shot||0),Number(btn.dataset.photo??selected?.dataset.pick??0))
    }
    if(btn.id==='manual'){
      player?.pause()
      manualReview(item,async body=>{
        const saved=await api(path+'/review','PATCH',body)
        item.raw.review=saved.review
        if(desk.isConnected)render()
      })
    }
  }
  choose(0)
}
async function detail(jid,id){
  const path='/jobs/'+jid, job=await api(path)
  if(generation!==id)return
  const root=$('#detail'),running=active(job),c=job.coverage,m=job.available_reel||job.media,ready=job.results?.length&&!running
  const interrupted=job.status==='failed'&&job.media.source==='reel'&&!job.media.format
  const mediaPath=job.available_reel?'/jobs/'+m.reused_from:path
  const failure=interrupted&&job.error==='播放器已切换'?'上次读取视频时，播放器信息发生变化，采样中断。':job.error
  const risk=hasPhotoRisk(job)
  const message=risk&&failure.startsWith('千问 VL 拒绝请求')?'千问请求失败，旧记录未保存具体错误码。':failure
  const riskNote=risk?'参考图中有百炼可能无法读取的来源。可通过「补图复审」排除风险图片，沿用同一视频。':''
  const warning=[...new Set([job.provider==='mock'?'模拟模式仅用于测试。' :'',message,riskNote,...(job.warnings||[]).filter(w=>w!==failure)].filter(Boolean))]
  const source=m.source==='reel'&&job.metadata.source_url
  if(running&&root.stopDeck){
    showProgress($('.liveStats',root),job)
    $('#cancel',root).disabled=job.cancel_requested
    $('#cancel',root).textContent=job.cancel_requested?'正在停止…':'取消任务'
    $('#stats',root).onclick=()=>stats(job)
    poll=setTimeout(()=>detail(jid,id).catch(e=>notify(e.message)),1200)
    return
  }
  root.stopDeck?.()
  root.stopDeck=null
  root.innerHTML=`<div class="title reportTitle"><div class="trail">
      <a href="#history" aria-label="返回审核记录" title="返回审核记录"><i data-i="back"></i></a>
      <h1>辅助审核</h1><span>${esc(job.filename)}</span></div>
      <div class="actions">${ready&&job.provider!=='mock'?'<button class="secondary" id="album" aria-label="景点画册" title="景点画册"><i data-i="album"></i>景点画册</button>':''}<button class="secondary" id="stats"><i data-i="info"></i>任务详情</button>
      ${running?`<button class="secondary" id="cancel" ${job.cancel_requested?'disabled':''}>${job.cancel_requested?'正在停止…':'取消任务'}</button>`:
      `${job.status!=='completed'?'<button class="secondary" id="retry">'+(job.available_reel?'用已有视频重新审核':'重新审核')+'</button>':''}
       ${job.provider==='qwen'&&job.media.format?'<button class="secondary" data-compare><i data-i="image"></i>补图复审</button>':''}`}</div></div>
      ${warning.length?`<div class="notice">${warning.map(esc).join('　')}</div>`:''}
      ${running?'<article class="running"></article>':
      `<div class="workspace">
        <article class="mediaCard"><div class="row"><h2><i data-i="film"></i>视频回放</h2>
        ${source?`<a href="${esc(source)}" rel="noreferrer" target="_blank">原帖 <i data-i="external"></i></a>`:''}</div>
        ${m.format?`<video controls playsinline preload="metadata" src="/api/v1${mediaPath}/media"></video>
          <div class="mediaMeta">${time(m.duration_ms)} <span>·</span> ${job.metadata.sampling_fps} FPS 采样 ${source?'<span>·</span> 无声':''}</div>
          ${m.reused?'<div class="mediaMeta">同一条 Reel 的本地回放</div>':''}
          <div id="locator"></div>`:'<p>暂无可播放视频</p>'}
        </article>
        <article class="desk">${ready?'':`<h2>${interrupted?'上次未完成视频读取':labels[job.status]}</h2><p>${esc(job.metadata.landmarks.map(t=>t.name).join('、'))}</p>
          ${interrupted?`<p>本次未调用识别模型。${job.available_reel?'已找到同一条 Reel 的完整视频，可直接沿用本次景点和参考图重新审核。':'可点击重新审核再次读取原帖。'}</p>`:''}`}</article>
      </div>`}`
  draw(root)
  $('#stats',root).onclick=()=>stats(job)
  if(running){
    root.stopDeck=postcards($('.running',root),job)
    showProgress($('.liveStats',root),job)
    poll=setTimeout(()=>detail(jid,id).catch(e=>notify(e.message)),1200)
  }
  const player=$('video',root)
  if(player)player.onerror=()=>notify('视频缺失或浏览器不支持此编码')
  if(ready)showDesk(job,root,path)
  root.onclick=async e=>{
    const btn=e.target.closest('button')
    if(!btn)return
    try{
      if(btn.id==='album'){player?.pause();browseAlbum(job)}
      if(btn.hasAttribute('data-compare')){player?.pause();compareDialog(job)}
      if(btn.id==='retry'&&confirm((risk?'将沿用原参考图，可能再次失败。如需更换图片，请取消并选择「补图复审」。\n':'')+'使用'+services[job.provider]+'重新分析全部画面并创建新任务？云端请求可能产生额外费用。')){
        btn.disabled=true
        location.hash=(await api(path+'/retry','POST')).job_id
      }
      if(btn.id==='cancel'){
        await api(path+'/cancel','POST')
        notify('已请求取消，正在等待当前操作结束')
      }
      if(btn.dataset.ms&&player){
        await previewSegment(player,Number(btn.dataset.ms),Number(btn.dataset.end))
      }
    }catch(err){btn.disabled=false;notify(err.message)}
  }
}
