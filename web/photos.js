'use strict'

// Browsers and Qwen fetch these URLs independently. Never proxy image bytes.
function sourceLink(photo, label){
  const href=esc(photo.url), domain=esc(new URL(photo.url).hostname)
  return `<a href="${href}" target="_blank" rel="noopener noreferrer" title="${esc(photo.title||domain)}">${label||domain} ↗</a>`
}
// Host-level hint only. The user can still pick any of these images.
function fragilePhoto(photo){
  return /(^|\.)(ytimg|pinimg)\.com$/.test(new URL(photo.url).hostname)
}
// Model picks first, then title matches in search order. Reference photos
// need not be landscape or large enough to fill the waiting screen.
function pickPreviews(previews){
  return previews.filter(p=>!p.previous&&!fragilePhoto(p))
    .sort((a,b)=>Number(!!b.recommended)-Number(!!a.recommended)).slice(0,2)
}
function photoPicker(root, target, initial=[],skipFragile=false){
  root.innerHTML=`<div class="row"><strong>网络参考图</strong><small class="count"></small></div>
    <div class="row photoSearch"><select aria-label="找图偏好"><option value="general">综合找图</option><option value="social">游客实拍</option></select>
    <input maxlength="90" aria-label="搜索角度" placeholder="角度，如夜景全貌"><button type="button" class="secondary">联网找图</button></div>
    <div class="socialSources" hidden><small>同时搜索平台原帖和全网图片，按工具用量计费。原帖供人工查看，仅所选图片参与比对。</small>
    <div class="postLinks"></div></div>
    <small role="status"></small><div class="candidates"></div>`
  const grid=$('.candidates',root), button=$('button',root), angle=$('input',root), status=$('[role=status]',root)
  const source=$('select',root), social=$('.socialSources',root), links=$('.postLinks',root)
  function showPosts(posts){
    social.hidden=source.value!=='social'
    links.replaceChildren()
    const {location,name}=target()
    if(social.hidden||!name)return
    const term=encodeURIComponent([location,name,angle.value.trim()].filter(Boolean).join(' '))
    for(const [key,label,href] of [
      ['douyin','抖音','https://www.douyin.com/search/'+term],
      ['xiaohongshu','小红书','https://www.xiaohongshu.com/search_result?keyword='+term]
    ]){
      const row=document.createElement('div')
      const urls=posts?.[key]||[]
      row.innerHTML=`<b>${label}</b><a href="${href}" target="_blank" rel="noopener noreferrer">站内搜 ↗</a>`
      for(const [i,url] of urls.entries()){
        const a=document.createElement('a')
        a.href=url
        a.target='_blank'
        a.rel='noopener noreferrer'
        a.textContent='原帖 '+(i+1)+' ↗'
        row.append(a)
      }
      if(posts&&!urls.length)row.insertAdjacentHTML('beforeend','<small>未搜到公开原帖</small>')
      links.append(row)
    }
  }
  source.onchange=()=>{
    showPosts()
    show([...selected.values()])
    status.textContent=selected.size?'已保留选图，点击找图获取新的候选。':''
  }
  angle.oninput=()=>showPosts()
  const selected=new Map(initial.filter(p=>!skipFragile||!fragilePhoto(p)).map(p=>[p.url,p]))
  if(selected.size<initial.length)status.textContent='已取消勾选百炼可能无法读取的来源，可手动选回。'
  let version=0
  function refresh(){
    $('.count',root).textContent='已选 '+selected.size+' / 3'
    for(const card of grid.children){
      const b=$('button',card)
      b.setAttribute('aria-pressed',String(selected.has(card.photo.url)))
      b.disabled=card.broken||(!selected.has(card.photo.url)&&selected.size>=3)
    }
  }
  function show(list,fill=null){
    grid.replaceChildren()
    for(const {title,url,recommended,previous} of list){
      const photo={url,title}, card=document.createElement('div')
      card.photo=photo
      card.innerHTML=`<button type="button" title="${esc(title)}" aria-label="选用 ${esc(title||url)}"><img referrerpolicy="no-referrer" alt="网络参考图"><span>${fragilePhoto(photo)?'读取风险':previous?'历史参考':recommended?'推荐':'候选'}</span></button>${sourceLink(photo)}`
      grid.append(card)
      const img=$('img',card)
      img.onload=()=>{
        const w=img.naturalWidth,h=img.naturalHeight
        $('button',card).title=`${w} × ${h}　${title||''}`
      }
      img.onerror=()=>{
        if(!grid.contains(card))return
        card.broken=true
        if(selected.delete(url)){
          if(fill)fill()
          else status.textContent='已取消无法预览的图片，请检查选择或换图。'
        }
        $('span',card).textContent='预览失败'
        refresh()
      }
      img.src=url
      $('button',card).onclick=()=>{
        fill=null
        status.textContent='点击图片切换选择，点击域名查看原图。'
        if(selected.has(url))selected.delete(url)
        else if(selected.size<3)selected.set(url,photo)
        refresh()
      }
    }
    refresh()
  }
  show(initial)
  async function search(){
    if(button.disabled)return
    const query=target()
    if(!query.name){status.textContent='请先填写景点名称';return}
    const id=++version
    button.disabled=source.disabled=angle.disabled=true
    show([...selected.values()])
    showPosts()
    status.textContent='正在搜索「'+query.name+'」'+(selected.size?'，下方仅保留已选图片。':'…')
    try{
      const data=await api('/references/search','POST',{...query,angle:angle.value.trim(),source:source.value})
      if(id!==version)return
      showPosts(data.posts)
      if(!data.photos.length){
        status.textContent='未找到匹配「'+query.name+'」的图片。可补充城市或更换搜索角度。'
        return
      }
      const list=data.photos.filter(p=>!selected.has(p.url))
      const kept=[...selected.values()]
      const count=data.photos.filter(p=>!p.previous).length
      const found=count?'找到 '+count+' 张相关图片。':'本次未找到相关新图。'
      const history=list.some(p=>p.previous)?'另附同景点历史参考图，可手动选用。':''
      function fill(){
        const available=list.filter((p,i)=>!grid.children[i].broken)
        const picks=pickPreviews(available)
        selected.clear()
        for(const {url,title} of picks)selected.set(url,{url,title})
        const extra=picks.filter(p=>!p.recommended).length
        const auto='已选 '+picks.length+' 张'+(extra?'，其中 '+extra+' 张按标题补选':'')+'，请核对画面。'
        status.textContent=found+history+(picks.length?auto:'请点击图片手动选择。')
        refresh()
      }
      if(kept.length){
        show([...kept,...list])
        status.textContent=found+history+'已保留选图。'
      }else{
        show(list,fill)
        fill()
      }
      button.textContent='重新找图'
    }catch(e){if(id===version)status.textContent=e.message}
    finally{if(id===version)button.disabled=source.disabled=angle.disabled=false}
  }
  button.onclick=search
  angle.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();search()}}
  return {
    search, get busy(){return button.disabled}, get photos(){return [...selected.values()]},
    reset(){
      version++
      selected.clear()
      show([])
      showPosts()
      button.disabled=source.disabled=angle.disabled=false
      button.textContent='联网找图'
      status.textContent=''
    }
  }
}
async function searchAll(button,pickers){
  const queue=pickers.filter(p=>!p.busy&&!p.photos.length)
  button.disabled=true
  const label=button.textContent
  button.textContent='正在找图…'
  try{
    for(let i=0;i<queue.length;i+=3)await Promise.all(queue.slice(i,i+3).map(p=>p.search()))
  }finally{button.disabled=false;button.textContent=label}
}
function hasPhotoRisk(j){
  return j.provider==='qwen'&&['failed','partial'].includes(j.status)&&
    /无法读取所选网络图片|千问 VL 拒绝请求|网络连接失败或请求超时/.test(j.error||'')&&
    j.metadata.landmarks.some(t=>t.online_photos?.some(fragilePhoto))
}
function compareDialog(j){
  const targets=j.metadata.landmarks
  dialog('补图复审',`<p class="sub">沿用本次视频和采样设置，保留原审核。联网找图和复审分别计费，后端仅保存网络图的网址和标题。</p>
    <button class="secondary fill">为未配图景点找图</button>
    ${targets.map(t=>`<section class="retarget"><h2>${esc(t.name)} <small>${esc(t.location)}</small></h2><div class="online"></div></section>`).join('')}
    <div class="row"><small role="alert"></small><button class="primary submit">开始复审</button></div>`,true)
  const content=$('#content'), fill=$('.fill',content), submit=$('.submit',content), msg=$('[role=alert]',content)
  const pickers=$$('.online',content).map((root,i)=>{
    const {name,location,online_photos}=targets[i]
    return photoPicker(root,()=>({name,location}),online_photos,hasPhotoRisk(j))
  })
  fill.onclick=()=>searchAll(fill,pickers)
  submit.onclick=async()=>{
    if(fill.disabled||pickers.some(p=>p.busy)){msg.textContent='请等待搜图完成';return}
    if(!pickers.some(p=>p.photos.length)){msg.textContent='请至少选用一张网络图片';return}
    const photos=Object.fromEntries(targets.map((t,i)=>[t.id,pickers[i].photos]))
    submit.disabled=true
    try{
      const doc=await api('/jobs/'+j.job_id+'/compare','POST',{photos})
      $('#dialog').close()
      location.hash=doc.job_id
    }catch(e){submit.disabled=false;msg.textContent=e.message}
  }
}
