const {spawn}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');
const base=process.argv[2]||'http://127.0.0.1:18765';
const profile=path.join(__dirname,'edge-test-'+Date.now());
const edge='C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const port=19321;
const p=spawn(edge,['--headless=new','--remote-debugging-port='+port,'--user-data-dir='+profile,'--no-first-run','--no-default-browser-check','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-extensions','--window-size=1440,900','about:blank'],{stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const check=(v,msg)=>{if(!v)throw Error(msg);console.log('PASS '+msg)};
async function retry(f,timeout=60000){const end=Date.now()+timeout;let last;while(Date.now()<end){try{let v=await f();if(v)return v;}catch(e){last=e}await sleep(500)}throw Error('Timed out '+(last?.message||''))}
let ws;let seq=0;const pending=new Map();let errors=[];
async function cmd(method,params={}){const id=++seq;return new Promise((res,rej)=>{const t=setTimeout(()=>{pending.delete(id);rej(Error('CDP timeout '+method))},20000);pending.set(id,{res,rej,t});ws.send(JSON.stringify({id,method,params}))})}
async function ev(expression){let v=await cmd('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(v.exceptionDetails)throw Error(v.exceptionDetails.text+' '+v.exceptionDetails.exception?.description);return v.result.value}
async function navigate(){await cmd('Page.navigate',{url:base+'/campaign?server=pennsylvania'});await retry(()=>ev("document.readyState==='complete' && !!document.getElementById('basemap-status')"),30000)}
async function snapshot(name){const shot=await cmd('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});fs.writeFileSync(path.join(__dirname,name+'.png'),Buffer.from(shot.data,'base64'))}
(async()=>{
 try{
  const pages=await retry(async()=>{const r=await fetch('http://127.0.0.1:'+port+'/json/list');return await r.json()},30000);
  ws=new WebSocket(pages.find(t=>t.type==='page').webSocketDebuggerUrl);
  await new Promise((res,rej)=>{ws.addEventListener('open',res,{once:true});ws.addEventListener('error',rej,{once:true})});
  ws.addEventListener('message',event=>{const m=JSON.parse(event.data);if(m.id){const h=pending.get(m.id);if(h){clearTimeout(h.t);pending.delete(m.id);m.error?h.rej(Error(JSON.stringify(m.error))):h.res(m.result)}}else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);else if(m.method==='Log.entryAdded'&&m.params.entry.level==='error')errors.push(m.params.entry.text)});
  for(const m of ['Page.enable','Runtime.enable','Network.enable','Log.enable'])await cmd(m);
  await navigate();
  let state=await retry(()=>ev("['english','fallback'].includes(document.getElementById('basemap-status')?.dataset.mode)?document.getElementById('basemap-status').dataset.mode:null"),60000);
  console.log('Map renderer: '+state+'; errors '+JSON.stringify(errors.slice(0,6)));
  check(state==='english','English vector basemap initialized');
  const zones=await retry(()=>ev("document.querySelectorAll('#list .row').length"),30000);
  check(zones>0,'Live campaign zone directory populated: '+zones);
  await retry(()=>ev("englishLayer.getMaplibreMap().queryRenderedFeatures({layers:['label_city','label_town','label_village']}).length"),30000);
  const details=await ev("({title:document.getElementById('campaign-title').textContent,zoom:map.getZoom(),attribution:document.querySelector('.leaflet-control-attribution').innerText,canvas:englishLayer.getMaplibreMap().getCanvas().width,fields:englishLayer.getMaplibreMap().getLayoutProperty('label_city','text-field'),rendered:englishLayer.getMaplibreMap().queryRenderedFeatures({layers:['label_city','label_town','label_village']}).length})");
  console.log(JSON.stringify(details));check(details.canvas>0&&details.rendered>0,'English map canvas and geographic labels rendered');check(details.attribution.includes('OpenFreeMap'),'Provider attribution visible');check(JSON.stringify(details.fields).includes('name_en'),'English-first names configured');
  await snapshot('desktop');
  const z=await ev("map.getZoom()");await ev("map.setZoom(Math.min(12,map.getZoom()+1));map.panBy([70,60]);true");await sleep(2500);
  check(await ev("map.getZoom()>"+z+" && document.getElementById('basemap-status').dataset.mode==='english'"),'Zoom and pan preserve English map');
  await ev("document.querySelector('#list .row').click();true");check(await ev("document.getElementById('detail').innerText.includes('Level')"),'Campaign zone selection works');
  await ev("document.getElementById('fit').click();true");await sleep(1200);
  await cmd('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await navigate();state=await retry(()=>ev("['english','fallback'].includes(document.getElementById('basemap-status')?.dataset.mode)?document.getElementById('basemap-status').dataset.mode:null"),60000);
  check(state==='english','Mobile-sized viewport renders English map');
  check(await ev("document.documentElement.scrollWidth<=innerWidth && document.getElementById('map').clientWidth>300"),'Mobile layout has no horizontal overflow');
  check(await ev("document.getElementById('fit').getBoundingClientRect().right<=innerWidth && document.getElementById('fit').getBoundingClientRect().width>0"),'Mobile Fit zones button fully visible');
  await snapshot('mobile');
  await cmd('Network.setBlockedURLs',{urls:['*tiles.openfreemap.org*']});await navigate();state=await retry(()=>ev("['english','fallback'].includes(document.getElementById('basemap-status')?.dataset.mode)?document.getElementById('basemap-status').dataset.mode:null"),60000);
  check(state==='fallback','Provider-blocked test activates standard basemap');
  check(await retry(()=>ev("document.querySelectorAll('#list .row').length>0 && [...document.querySelectorAll('.leaflet-tile')].some(i=>i.complete&&i.naturalWidth>0)"),30000),'Fallback tiles and campaign zones remain visible');
  await snapshot('fallback');
  await cmd('Network.setBlockedURLs',{urls:[]});
  console.log('BROWSER TEST PASS');
 }catch(e){console.error(e.stack);console.log('Browser errors '+JSON.stringify(errors.slice(-12)));try{console.log('Diagnostic '+JSON.stringify(await ev("({zoom:map.getZoom(),glZoom:englishLayer?.getMaplibreMap()?.getZoom(),center:englishLayer?.getMaplibreMap()?.getCenter(),sources:englishLayer?.getMaplibreMap()?.getStyle().sources,loaded:englishLayer?.getMaplibreMap()?.isSourceLoaded('openmaptiles'),features:englishLayer?.getMaplibreMap()?.queryRenderedFeatures().length,labels:englishLayer?.getMaplibreMap()?.querySourceFeatures('openmaptiles',{sourceLayer:'place'}).slice(0,3).map(f=>f.properties)})")))}catch{}try{if(ws)await snapshot('failed')}catch{}process.exitCode=1}
 finally{if(ws)ws.close();p.kill();await sleep(500);try{fs.rmSync(profile,{recursive:true,force:true})}catch{}}
})();