// This function is serialized into the playback page. Keep it self-contained.
module.exports = async function captureSample(v,[ms,info,fps]){
  function validate(){
    if(!v.isConnected)throw Error('原帖播放器已重新加载，读取中断')
    if(!Number.isFinite(v.duration)||Math.abs(v.duration*1000-info.duration)>500/fps)
      throw Error('视频时长发生明显变化，读取中断')
    if(v.mediaKeys)throw Error('该播放器不支持画面读取')
    if(!v.videoWidth||Math.abs(v.videoWidth*info.height/(v.videoHeight*info.width)-1)>.01)
      throw Error('播放画面比例发生变化，读取中断')
  }
  validate()
  v.pause()
  const target=Math.min(ms,Math.max(0,v.duration*1000-1))
  v.currentTime=target/1000
  for(let i=0;i<200 && (v.seeking||v.readyState<2);i++)
    await new Promise(resolve=>setTimeout(resolve,25))
  validate()
  if(v.seeking||v.readyState<2||Math.abs(v.currentTime*1000-target)>450/fps)throw Error('播放时间定位失败')
  const c=document.createElement('canvas'),ratio=Math.min(1,1280/Math.max(info.width,info.height))
  c.width=Math.round(info.width*ratio);c.height=Math.round(info.height*ratio)
  c.getContext('2d').drawImage(v,0,0,c.width,c.height)
  try{return c.toDataURL('image/jpeg',.92).split(',')[1]}
  catch{throw Error('播放器限制画面读取')}
}
