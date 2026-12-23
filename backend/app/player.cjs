// Isolated public playback. No saved profile, media URL extraction or account session.
const {chromium} = require('playwright-core')
const fs = require('node:fs')
const captureSample = require('./sample.cjs')
const path = require('node:path')
const [code, dest, rateText, maxText, bytesText] = process.argv.slice(2)
const fps=Number(rateText), max=Number(maxText), maxBytes=Number(bytesText)
const send=value=>process.stdout.write(JSON.stringify(value)+'\n')
const fail=message=>{throw new Error(message)}
const allowed = url => {
  const u = new URL(url)
  return u.protocol==='https:' && !u.port && !u.username && !u.password &&
    ['instagram.com','cdninstagram.com','fbcdn.net'].some(host=>u.hostname===host||u.hostname.endsWith('.'+host))
}
function correct(url){
  return allowed(url) && ['instagram.com','www.instagram.com','m.instagram.com'].includes(new URL(url).hostname) &&
    new RegExp('^/(?:[a-zA-Z0-9._]+/)?(?:reel|reels|p)/'+code+'/?$').test(new URL(url).pathname)
}
let browser
async function main(){
  if(!/^[a-zA-Z0-9_-]{5,40}$/.test(code)||![10,20].includes(fps))fail('参数错误')
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy
  const opts = {channel:'chrome',headless:true,chromiumSandbox:true}
  if(proxy)opts.proxy={server:proxy}
  browser=await chromium.launch(opts)
  const ctx=await browser.newContext({viewport:{width:1440,height:1500},acceptDownloads:false, serviceWorkers:'block'})
  const page=await ctx.newPage()
  await ctx.route('**/*', route=>{
    const req=route.request()
    if(!allowed(req.url()) || (req.isNavigationRequest() && !correct(req.url())))return route.abort()
    return route.continue()
  })
  const url='https://www.instagram.com/reel/'+code+'/'
  const res=await page.goto(url,{waitUntil:'domcontentloaded',timeout:35000})
  if(!res?.ok()||!correct(page.url())) fail('原帖无法公开访问')
  const video=page.locator('video:visible').first()
  try{await video.waitFor({timeout:22000})}catch{fail('未找到公开播放器，视频可能需要登录、已删除或暂时不可用')}
  const close=page.getByRole('button',{name:/^(Close|关闭)$/i}).first()
  if(await close.isVisible())await close.click({timeout:3000}).catch(()=>{})
  await video.scrollIntoViewIfNeeded()
  const handle=await video.elementHandle()
  const info=await handle.evaluate(async (v,max)=>{
    v.muted=true
    try{await Promise.race([v.play(),new Promise(resolve=>setTimeout(resolve,7000))])}catch{}
    for(let i=0;i<120&&!(v.readyState>=2&&v.videoWidth&&isFinite(v.duration));i++)
      await new Promise(resolve=>setTimeout(resolve,100))
    if(!v.videoWidth||!v.duration||!isFinite(v.duration)||v.readyState<2)throw Error('播放器没有加载出视频画面')
    if(v.duration>max)throw Error('视频超过时长上限')
    if(v.mediaKeys)throw Error('该播放器不支持画面读取')
    v.pause()
    return {duration:Math.round(v.duration*1000),width:v.videoWidth,height:v.videoHeight}
  },max)
  send(info)
  let size=0
  // Metadata can settle by a fraction of a frame after the first seek.
  // Keep the same element, post, aspect ratio and initial sampling grid.
  for(let n=0; n*1000/fps<info.duration; n++){
    if(!correct(page.url()))fail('播放页面发生变化，已停止读取')
    const ms=n*1000/fps
    const data=await handle.evaluate(captureSample,[ms,info,fps])
    if(!correct(page.url()))fail('播放页面发生变化，已停止读取')
    const raw=Buffer.from(data,'base64')
    size+=raw.length
    if(size>maxBytes)fail('采样数据过大，请缩短视频或降低采样率')
    fs.writeFileSync(path.join(dest,n+'.jpg'),raw)
    if(n%fps===0)send({ms})
  }
  send({complete:true})
}
main().catch(e=>{
  const reason=e.message.match(/[\u4e00-\u9fff][\u4e00-\u9fff，、]+/)?.[0]
  let detail='公开播放器加载失败，请检查链接和网络后重试'
  if(e.message.includes('browserType.launch'))detail='无法启动 Google Chrome，请检查本机安装'
  else if(e.message.includes('net::ERR_')) detail+='（'+e.message.match(/net::ERR_[A-Z_]+/)[0]+'）'
  send({error:reason||detail})
  process.exitCode=1
}).finally(async()=>{await browser?.close()})
