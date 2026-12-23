'use strict'
const $ = (s, root = document) => root.querySelector(s)
const $$ = (s, root = document) => [...root.querySelectorAll(s)]
const icons = {
  pause:'M8 5v14M16 5v14',
  album:'M3 5h18v14H3zM3 16l5-5 4 4 3-3 6 6M15 9h.01',
  left:'M15 5l-7 7 7 7',right:'M9 5l7 7-7 7',back:'M20 12H4m7-7-7 7 7 7',
  spark:'M10 3q1 8 9 9-8 1-9 9-1-8-9-9 8-1 9-9zM19 2v6m-3-3h6M20 16v4m-2-2h4',
  check:'M4 12l5 5L20 6',info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v5m0-9v.2',
  alert:'M10 4q2-3 4 0l8 14q1 2-2 2H4q-3 0-2-2zM12 9v4m0 3v.1',
  external:'M11 5H5q-2 0-2 2v12q0 2 2 2h12q2 0 2-2v-6M11 13 21 3m-7 0h7v7',
  zoom:'M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5',
  globe:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2q-9 10 0 20 9-10 0-20',
  edit:'M16 4l4 4M4 16 17 3q1-1 2 0l2 2q1 1 0 2L8 20l-5 1zM13 21h8',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  history:'M3 5v5h5M3.5 10a9 9 0 1 1 1.4 7M12 7v5l3 2',
  settings:'M9 3l.6-1h4.8l.6 2 2 1 2-.4 2.5 4-1.5 2v2.8l1.5 2-2.5 4-2-.4-2 1-.6 2H9.6L9 20l-2-1-2 .4-2.5-4 1.5-2v-2.8l-1.5-2 2.5-4 2 .4 2-1z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 5 2.3Q12 12 12 14M12 17h.01',
  film:'M4 4h16q2 0 2 2v12q0 2-2 2H4q-2 0-2-2V6q0-2 2-2zM10 9l5 3-5 3Z',
  pin:'M20 10q0 5-8 12-8-7-8-12a8 8 0 1 1 16 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  upload:'M12 16V3M6.5 8.5 12 3l5.5 5.5M3 14v4q0 3 3 3h12q3 0 3-3v-4',
  link:'M9 15l6-6M10 7l3-3a5 5 0 0 1 7 7l-3 3M14 17l-3 3a5 5 0 0 1-7-7l3-3',
  stack:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  focus:'M3 8V3h5m8 0h5v5m0 8v5h-5m-8 0H3v-5M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  plus:'M12 5v14M5 12h14',x:'M5 5l14 14M19 5 5 19',
  trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  image:'M21 13v6q0 2-2 2H5q-2 0-2-2V5q0-2 2-2h8M3 17l5-5 4 4 4-4 5 5M9 8a1 1 0 1 1-2 0 1 1 0 1 1 2 0M19 2v8m-4-4h8',
  play:'M6 4q0-2 2-1l13 8q1 1 0 2L8 21q-2 1-2-1z',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5',
  shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5zM8.5 11.5l2.5 2.5 5-5'
}
function draw(root=document) {
  $$('i[data-i]',root).forEach(el=>{
    el.outerHTML = `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[el.dataset.i]}"/></svg>`
  })
}
const labels={queued:'等待审核',capturing:'读取 Reel 画面',preprocessing:'提取画面',analyzing:'初筛景点',verifying:'精查候选',completed:'审核完成',partial:'分析不完整',cancelled:'已取消',failed:'审核失败',paused:'审核暂停',detected:'已检测到',uncertain:'待复核',not_detected:'未检测到'}
const esc = v => String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
const badge = s => `<span class="badge ${s}">${labels[s]}</span>`
const time = ms => [Math.floor(ms/60000),Math.floor(ms/1000)%60].map(n=>String(n).padStart(2,'0')).join(':')+'.'+String(ms%1000).padStart(3,'0').replace(/0{1,2}$/,'')
const date = s => new Date(s).toLocaleString('zh-CN',{hour12:false})
let config, file, timer, poll, generation=0
function notify(message){
  clearTimeout(timer)
  $('#toast').textContent=message
  $('#toast').hidden=false
  timer=setTimeout(()=>$('#toast').hidden=true,4200)
}
function dialog(title,html,wide=false){
  $('#dialogTitle').textContent=title
  $('#content').innerHTML=html
  $('#dialog').classList.toggle('wide',wide)
  $('#dialog').showModal()
}
$('#close').onclick=()=>$('#dialog').close()
async function api(path,method='GET',body){
  const opt={method,body}
  if(body && !(body instanceof FormData)){
    opt.body=JSON.stringify(body)
    opt.headers={'Content-Type':'application/json'}
  }
  let r=await fetch('/api/v1'+path,opt)
  if(r.status===401){
    // The local service rotates its session cookie when restarted.
    await fetch('/',{cache:'no-store'})
    r=await fetch('/api/v1'+path,opt)
  }
  if(r.status===204)return
  const data=await r.json()
  if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'请检查提交的文件和信息')
  return data
}
const services={gemini:'Google Gemini',qwen:'阿里云百炼',mock:'本地模拟'}
function chooseProvider(){
  const name=$('#provider').value
  $('#create').dataset.provider=name
  const service=config.services[name]
  $('#selection').textContent='本次审核使用 '+service.model
  $('#privacy').textContent=name==='mock'?'模拟模式仅按色块验证流程，不调用云端服务。':
    service.configured?`仅上传审核所需画面与景点信息，不含音频。本地数据保留 ${config.retention_days} 天。`:
    `尚未配置 ${name==='qwen'?'DASHSCOPE_API_KEY':'GEMINI_API_KEY'}，请在 .env 填写后刷新页面。`
  $('#service span').textContent=name==='mock'?'模拟模式':service.configured?'本地服务在线':'待配置密钥'
  $('#service').classList.toggle('warn',!service.configured||name==='mock')
}
function settings(){
  if(!config)return notify('服务未连接，请检查本地后端')
  const name=$('#provider').value, service=config.services[name]
  dialog('服务设置',`<p>识别服务　${esc(service.model)}<br>当前状态　${name==='mock'?'模拟测试，不会连接云端':service.configured?'已填写密钥，未验证可用性':'尚未配置密钥'}<br>任务上限　${config.max_calls} 次请求<br>本地留存　${config.retention_days} 天</p>
  <p>可在视频来源右侧切换服务。在项目根目录 .env 中填写对应密钥后刷新页面，修改模型或其他配置需重启后端。</p>
  <p>Google Gemini　GEMINI_API_KEY<br>阿里云百炼　DASHSCOPE_API_KEY</p>
  <p>请核对所选服务的数据保留与计费政策。审核失败时不会切换服务。删除本地记录仅清理本机文件。</p>`)
}
$('#settings').onclick=$('#service').onclick=settings
$('#help').onclick=()=>dialog('使用指南','<p>1　粘贴公开的 Instagram Reel 链接，或切换到本地视频。链接模式会读取公开播放器画面，无法公开播放的内容会提示失败。</p><p>2　填写一个或多个景点。选择千问后可点击「联网找图」，核对推荐照片或手动换图。搜图单独计费，短镜头建议选精细模式。</p><p>3　点击开始审核。仅将抽帧、参考图与景点信息提交给模型，不发送音频和来源链接。</p><p>4　在审核记录中查看结果。在辅助审核中切换景点，点击关键帧放大对照，点击时间回放。置信度仅表示对应判断的把握程度。通过「填写结论」保存人工复核。片段边界为采样估计，未检测到不等于没有出现。请人工核实后再作决定。</p>')
function chooseSource(link){
  $('#linkPane').hidden=!link
  $('#filePane').hidden=link
  $('#url').required=link
  $('#url').disabled=!link
  $('#linkTab').setAttribute('aria-pressed',String(link))
  $('#fileTab').setAttribute('aria-pressed',String(!link))
  $('#player').pause()
}
$('#linkTab').onclick=()=>chooseSource(true)
$('#fileTab').onclick=()=>chooseSource(false)
function selectVideo(f){
  if(f && (!/\.(mp4|webm)$/i.test(f.name)||!f.size||f.size>config.max_video_mb*1024**2))
    return notify('请选择符合大小限制的 MP4 或 WebM 视频')
  const p=$('#player')
  if(file)URL.revokeObjectURL(p.src)
  p.pause()
  p.removeAttribute('src')
  p.load()
  file=f
  $('#drop').hidden=!!f
  $('#preview').hidden=!f
  $('#video').value=''
  if(!f)return
  $('#filename').textContent=f.name
  $('#info').textContent='读取视频信息…'
  p.onloadedmetadata=()=>{
    $('#info').textContent=`${p.videoWidth} × ${p.videoHeight}　${(f.size/1048576).toFixed(2)} MB　${isFinite(p.duration)?time(Math.round(p.duration*1000)):'时长待解析'}`
    if(isFinite(p.duration)&&p.duration>config.max_seconds)notify('视频过长，请重新选择')
  }
  p.onerror=()=>$('#info').textContent='无法预览，提交时将尝试本地解码'
  p.src=URL.createObjectURL(f)
}
$('#drop').onclick=()=>$('#video').click()
$('#video').onchange=e=>selectVideo(e.target.files[0])
$('#remove').onclick=()=>selectVideo()
$('#drop').ondragover=e=>{e.preventDefault();$('#drop').classList.add('over')}
$('#drop').ondragleave=()=>$('#drop').classList.remove('over')
$('#drop').ondrop=e=>{e.preventDefault();$('#drop').classList.remove('over');selectVideo(e.dataTransfer.files[0])}
function fpsNote(){
  $('#fpsnote').textContent=$('[name=fps]:checked').value==='5'?'每 0.2 秒采样一次，适合大多数视频。':'每 0.1 秒采样一次，更适合短镜头，耗时和费用更高。'
}
$$('[name=fps]').forEach(el=>el.onchange=fpsNote)
function renumber(){
  const rows=$$('.target')
  $('#count').textContent=rows.length+' / 10'
  $('#add').disabled=rows.length>=10
  rows.forEach((row,i)=>{
    $('.targettitle span',row).textContent=String(i+1).padStart(2,'0')
    $('.del',row).hidden=rows.length===1
  })
}
function clearRow(row){
  $$('.thumb img',row).forEach(im=>URL.revokeObjectURL(im.src))
  row.remove()
}
function addTarget(focus){
  const row=$('#landmark').content.firstElementChild.cloneNode(true)
  $('#targets').append(row)
  const name=$('[name=name]',row), place=$('[name=location]',row)
  row.picker=photoPicker($('.online',row),()=>({name:name.value.trim(),location:place.value.trim()}))
  name.oninput=place.oninput=row.picker.reset
  draw(row)
  renumber()
  if(focus)$('[name=name]',row).focus()
  $('.del',row).onclick=()=>{clearRow(row);renumber()}
  const input=$('[type=file]',row),pick=$('.pick',row)
  pick.onclick=()=>input.click()
  function refresh(){
    pick.hidden=$$('.thumb',row).length>=5
    $('.refs small',row).hidden=!!$('.thumb',row)
  }
  input.onchange=()=>{
    for(const ref of input.files){
      if($$('.thumb',row).length>=5){notify('每个景点最多上传 5 张参考图');break}
      if(ref.size>5242880||!['image/jpeg','image/png','image/webp'].includes(ref.type)){
        notify('请选择 5 MB 以内的 JPEG、PNG 或 WebP 图片');continue
      }
      const el=document.createElement('button'),img=new Image()
      el.type='button';el.className='thumb';el.title='移除 '+ref.name;el.file=ref
      img.src=URL.createObjectURL(ref);img.alt=ref.name
      el.append(img);pick.before(el)
      el.onclick=()=>{URL.revokeObjectURL(img.src);el.remove();refresh()}
      refresh()
    }
    input.value=''
  }
}
$('#add').onclick=()=>addTarget(true)
$('#fill').onclick=()=>searchAll($('#fill'),$$('.target').map(row=>row.picker))
$('#create').onsubmit=async e=>{
  e.preventDefault()
  const link=!$('#linkPane').hidden
  if(!link&&!file)return notify('请先选择视频')
  if(!config?.services[$('#provider').value]?.configured)return settings()
  if(!link&&isFinite($('#player').duration)&&$('#player').duration>config.max_seconds)return notify('视频过长，请重新选择')
  const online=$('#provider').value==='qwen'
  if(online&&($('#fill').disabled||$$('.target').some(row=>row.picker.busy)))return notify('请等待联网找图完成')
  const metadata={provider:$('#provider').value,source_url:link?$('#url').value.trim():'',sampling_fps:Number($('[name=fps]:checked').value),
    landmarks:$$('.target').map((row,i)=>({
      id:'lm_'+(i+1),name:$('[name=name]',row).value.trim(),location:$('[name=location]',row).value.trim(),
      aliases:$('[name=aliases]',row).value.split(/[,，、]/).map(v=>v.trim()).filter(Boolean),
      visual_criteria:$('[name=criteria]',row).value.trim(),reference_ids:[],online_photos:online?row.picker.photos:[],files:$$('.thumb',row).map(el=>el.file)
    }))}
  if(metadata.landmarks.some(l=>!l.name))return notify('景点名称不能为空')
  const form=new FormData()
  if(!link)form.append('video',file)
  $('#create').inert=true
  $('#start').textContent='正在提交…'
  try{
    for(const l of metadata.landmarks){
      for(const ref of l.files){
        const fd=new FormData()
        fd.append('file',ref)
        l.reference_ids.push((await api('/references','POST',fd)).reference_id)
      }
      delete l.files
    }
    form.append('metadata',JSON.stringify(metadata))
    const doc=await api('/jobs','POST',form)
    selectVideo()
    $$('.target').forEach(clearRow)
    $('#create').reset()
    $('#provider').value=metadata.provider
    chooseProvider()
    addTarget(false);fpsNote()
    location.hash=doc.job_id
  }catch(err){notify(err.message)}
  finally{$('#create').inert=false;$('#start').innerHTML='<i data-i="play"></i>开始审核';draw($('#start'))}
}
async function historyPage(){
  const id=++generation
  const list=await api('/jobs?q='+encodeURIComponent($('#search').value))
  if(id!==generation)return
  $('#historyCount').textContent=list.length+' 条记录'
  $('#list').innerHTML=list.map(j=>`<a class="entry" href="#${j.job_id}"><span class="entryIcon"><i data-i="film"></i></span><div class="entryName"><strong>${esc(j.filename)}</strong>
    <small>${date(j.created_at)}　${j.provider==='mock'?'模拟 · ':''}${esc(j.metadata.landmarks.map(l=>l.name).join('、'))}</small></div><span class="historyMode">${j.metadata.landmarks.some(t=>t.online_photos?.length)?'联网配图':'视频分析'}</span>${badge(j.status)}<i data-i="right"></i></a>`).join('')||'<div class="empty">暂无审核记录</div>'
  draw($('#list'))
  if(list.some(j=>active(j)))poll=setTimeout(()=>historyPage().catch(e=>notify(e.message)),1800)
}
$('#search').oninput=()=>{clearTimeout(poll);historyPage().catch(e=>notify(e.message))}
const active=j=>['queued','capturing','preprocessing','analyzing','verifying'].includes(j.status)
async function route(){
  $('#dialog').close()
  clearTimeout(poll)
  const id=++generation,hash=location.hash.slice(1)
  const page=/^job_[a-f0-9]{32}$/.test(hash)?'detail':hash==='history'?'history':'new'
  $$('main>section').forEach(s=>s.hidden=s.id!==page)
  $$('nav a').forEach(el=>el.classList.toggle('active',el.dataset.page===(page==='new'?'new':'history')))
  $$('video').forEach(el=>el.pause())
  $('#detail').stopDeck?.()
  $('#detail').stopDeck=null
  $('#detail').replaceChildren()
  window.scrollTo(0,0)
  try{
    if(page==='history')await historyPage()
    if(page==='detail')await detail(hash,id)
  }catch(e){notify(e.message);if(page==='detail')location.hash='history'}
}
async function init(){
  draw();addTarget(false);fpsNote()
  window.onhashchange=route
  try{
    config=await api('/health')
    $('#limits').textContent=`支持 MP4、WebM，最大 ${config.max_video_mb} MB，最长 ${config.max_seconds} 秒`
    const selector=$('#provider')
    for(const [name,s] of Object.entries(config.services)){
      selector.add(new Option(s.model+(s.configured?'':' · 未配置'), name, name===config.provider, name===config.provider))
    }
    selector.onchange=chooseProvider
    chooseProvider()
  }catch(e){$('#service span').textContent='连接失败';notify(e.message)}
  await route()
}
init()
