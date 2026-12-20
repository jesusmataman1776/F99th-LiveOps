'use strict';
const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
let site = params.get('server') === 'georgia' ? 'georgia' : params.get('server') === 'pennsylvania' ? 'pennsylvania' : null;
const serverName = s => s === 'georgia' ? 'Georgia' : 'Pennsylvania';
const map = L.map('map', {zoomSnap:0.25,minZoom:2,maxZoom:14}).setView([20,0],2);
map.attributionControl.setPrefix(false);
// Keep the standard basemap and campaign overlays available if the English renderer fails.
const raster = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
  attribution:'<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a> · Leaflet'
}).addTo(map);
const basemapStatus = $('basemap-status');
const pane = map.createPane('englishBasemap');
pane.style.zIndex = '210';
pane.style.visibility = 'hidden';
let englishLayer, englishReady = false, englishFailed = false, basemapTimer;
function showFallback(){
  if(englishFailed) return;
  englishFailed = true;
  clearTimeout(basemapTimer);
  pane.style.visibility = 'hidden';
  if(englishLayer && map.hasLayer(englishLayer)){
    try{ map.removeLayer(englishLayer); }catch{}
  }
  if(!map.hasLayer(raster)) raster.addTo(map);
  basemapStatus.textContent = 'Standard map · English map unavailable';
  basemapStatus.dataset.mode = 'fallback';
}
function loadAsset(tag, url, integrity){
  return new Promise((resolve,reject)=>{
    const el = document.createElement(tag);
    if(tag==='script') el.src=url;
    else {el.rel='stylesheet';el.href=url;}
    el.integrity=integrity;
    el.crossOrigin='anonymous';
    const timeout=setTimeout(()=>{el.remove();reject(Error('Map asset timeout'));},12000);
    el.onload=()=>{clearTimeout(timeout);resolve();};
    el.onerror=()=>{clearTimeout(timeout);el.remove();reject(Error('Map asset unavailable'));};
    document.head.append(el);
  });
}
const hasPlaceName = value => Array.isArray(value) ? value.some(hasPlaceName) :
  typeof value==='string' && /^(name|name_en|name:en|name:latin|name:nonlatin)$/.test(value);
async function initEnglishBasemap(){
  try{
    // Avoid registering a vector layer at all on browsers without WebGL2.
    const probe=document.createElement('canvas').getContext('webgl2');
    if(!probe) throw Error('WebGL2 unavailable');
    probe.getExtension('WEBGL_lose_context')?.loseContext();
    await Promise.all([
      loadAsset('script','https://unpkg.com/maplibre-gl@5.6.0/dist/maplibre-gl.js','sha384-GfxBM9x46BaAFxtCq39Fxir8fNZ4VDnwgfi6Kzi5/F1tAFsm0amuuV8kd+Pxzuf/'),
      loadAsset('link','https://unpkg.com/maplibre-gl@5.6.0/dist/maplibre-gl.css','sha384-Nq6PQ+9vJPvw7U/VfDELyrWoGQMsy0gi6QShhaSrGzkpF5KkM40csg2leky+YMTd')
    ]);
    await loadAsset('script','https://unpkg.com/@maplibre/maplibre-gl-leaflet@0.0.22/leaflet-maplibre-gl.js','sha384-4CB9Vtol9LN6lGgBCvmPLbUEZwilrqIvPieSRurgAXAB7FVJaLS9n8WyAIA5wjQ+');
    const response=await fetch('https://tiles.openfreemap.org/styles/positron',{signal:AbortSignal.timeout(12000)});
    if(!response.ok) throw Error('Map style unavailable');
    const style=await response.json();
    let changed=0;
    for(const entry of style.layers){
      const field=entry.layout?.['text-field'];
      if(entry.type==='symbol' && hasPlaceName(field)){
        entry.layout['text-field']=['coalesce',['get','name_en'],['get','name:en'],['get','name:latin'],['get','name']];
        changed++;
      }
    }
    if(!changed) throw Error('Map style has no geographic labels');
    englishLayer=L.maplibreGL({
      style,pane:'englishBasemap',interactive:false,
      attribution:'<a href="https://openfreemap.org/">OpenFreeMap</a> © OpenMapTiles · <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
    });
    // The pinned adapter's onRemove assumes its GL constructor succeeded.
    // Make partial initialization safe so Leaflet can always detach its events.
    const removeVector=englishLayer.onRemove;
    englishLayer.onRemove=function(targetMap){
      if(this.getMaplibreMap()) {
        try { removeVector.call(this,targetMap); return; } catch{}
      }
      this.getContainer()?.remove();
    };
    englishLayer.addTo(map);
    const gl=englishLayer.getMaplibreMap();
    let errors=0;
    basemapTimer=setTimeout(showFallback,20000);
    gl.on('error',()=>{if(++errors>=4)showFallback();});
    gl.getCanvas().addEventListener('webglcontextlost',showFallback,{once:true});
    gl.on('idle',()=>{
      if(englishFailed)return;
      errors=0;
      if(englishReady)return;
      englishReady=true;
      clearTimeout(basemapTimer);
      pane.style.visibility='visible';
      map.removeLayer(raster);
      basemapStatus.textContent='English map · Latin names where available';
      basemapStatus.dataset.mode='english';
    });
  }catch{showFallback();}
}
const layer = L.layerGroup().addTo(map);
const sides = [2,1,0,-1];
const labels = ['Blue','Red','Neutral','Inactive'];
const colors = ['#4aaeff','#ff646c','#f4c864','#9baabb'];
const color = z => colors[sides.indexOf(z.side)];
const point = z => [z.lat,z.lon];
let data, selected, offline = false, pending = false;
const missionKey = v => String(v||'').replace(/\\/g,'/').split('/').pop().replace(/\.miz$/i,'').toLowerCase();
const visible = () => data.zones.filter(z => z.side !== -1 || $('inactive').checked);
function fit(){
  if(data && visible().length) map.fitBounds(visible().map(point),{padding:[35,35],maxZoom:9});
}
function item(tag, value){
  const el = document.createElement(tag);
  el.textContent = value;
  return el;
}
function dot(c){
  const el = item('i','');
  el.className = 'dot';
  el.style.setProperty('--side',c);
  return el;
}
function focusZone(z){
  selected = z.name;
  map.setView(point(z),Math.max(9,map.getZoom()),{animate:false});
  draw();
  if(innerWidth<=800) $('map').scrollIntoView({block:'center'});
}
function directory(){
  if(!data) return;
  const query = $('query').value.toLowerCase().trim();
  const rows = visible().filter(z => z.name.toLowerCase().includes(query))
    .sort((a,b)=>a.name.localeCompare(b.name)).map(z=>{
      const row = item('button',z.name);
      row.className='row';
      row.setAttribute('aria-pressed',String(z.name===selected));
      row.prepend(dot(color(z)));
      row.append(item('span',labels[sides.indexOf(z.side)]));
      row.onclick=()=>focusZone(z);
      return row;
    });
  $('list').replaceChildren(...(rows.length?rows:[item('p','No matching visible zones.')]));
}
function draw(){
  if(!data) return;
  layer.clearLayers();
  const zones = new Map(visible().map(z=>[z.name,z]));
  const chosen = zones.get(selected);
  if(!chosen) selected=null;
  $('detail').textContent=chosen ? chosen.name+' · '+labels[sides.indexOf(chosen.side)]+' · Level '+chosen.level+
    ' · '+chosen.lat.toFixed(3)+'°N '+chosen.lon.toFixed(3)+'°E' : 'Select a zone for details.';
  if($('links').checked) for(const [a,b] of data.links){
    if(!zones.has(a)||!zones.has(b)) continue;
    const hot = a===selected || b===selected;
    L.polyline([point(zones.get(a)),point(zones.get(b))],{
      interactive:false,weight:hot?3:1.6,color:hot?'#ffe59c':'#a6d4ee',opacity:hot?1:.65
    }).addTo(layer);
  }
  const boxes=[];
  for(const z of [...zones.values()].sort((a,b)=>Number(b===chosen)-Number(a===chosen))){
    const pin = L.circleMarker(point(z),{radius:z===chosen?10:6,weight:2,
      color:z===chosen?'#fff2ae':'#071528',fillColor:color(z),fillOpacity:1}).addTo(layer);
    const {x,y}=map.latLngToLayerPoint(point(z));
    const w=z.name.length*7+18;
    const left=map.latLngToContainerPoint(point(z)).x+w>map.getSize().x;
    const start=left?x-w:x;
    const show=z===chosen || ($('names').checked && !boxes.some(([u,v,r])=>Math.abs(y-v)<22 && start<r && start+w>u));
    if(show) boxes.push([start,y,start+w]);
    pin.bindTooltip(item('span',z.name),{permanent:show,direction:left?'left':'right',offset:[left?-9:9,0]});
    pin.on('click',()=>focusZone(z));
  }
  directory();
}
function health(){
  const age=data ? Date.now()/1000-data.saved : Infinity;
  const good=!offline && data?.state==='Running' && age<=180;
  $('status').classList.toggle('ok',good);
  $('status').textContent=offline ? (data?'Feed unavailable · Last verified campaign':'No verified active campaign save') :
    good?'Running · Recent save':data.state==='Running'?'Running · Save overdue':data.state+' · Saved snapshot';
}
function render(){
  const [blue,red,neutral,inactive]=data.counts;
  const total=blue+red+neutral;
  $('score').textContent=total?(100*blue/total).toFixed(1)+'%':'—';
  $('fraction').textContent=blue+' of '+total+' Blue';
  $('counts').replaceChildren();
  $('bar').replaceChildren();
  data.counts.forEach((n,i)=>{
    const count=item('div',labels[i]+'  '+n);
    count.prepend(dot(colors[i]));
    $('counts').append(count);
    if(i<3 && total){
      const part=item('i','');
      part.style.width=100*n/total+'%';
      part.style.background=colors[i];
      $('bar').append(part);
    }
  });
  $('saved').textContent='Saved '+new Date(data.saved*1000).toLocaleString('en-US',{
    timeZone:'America/New_York',month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'});
  $('note').textContent=(total+inactive-data.zones.length)+' hidden zones included in totals only. Inactive zones excluded from control.';
  health();
  draw();
}
function clearCampaign(message){
  data=null; selected=null; layer.clearLayers();
  $('campaign-title').textContent=message;
  $('terrain-label').textContent='';
  $('score').textContent='—'; $('fraction').textContent='Awaiting verified save';
  for(const id of ['counts','bar','list']) $(id).replaceChildren();
  for(const id of ['saved','note']) $(id).textContent='';
  $('detail').textContent='Select a zone for details.';
  offline=true;health();
  map.setView([20,0],2);
}
function active(s){
  return (s?.connected===true||s?.status_live===true) && ['Running','Paused'].includes(s.mission_state) &&
    /(?:^|[^a-z0-9])foothold(?:[^a-z0-9]|$)/i.test(s.mission||'');
}
async function refresh(){
  if(pending)return;
  pending=true;
  let knownMission=null;
  try{
    // The active mission is checked independently of cached campaign progress.
    const status=await fetch('/api/world',{cache:'no-store',signal:AbortSignal.timeout(9000)});
    if(!status.ok)throw Error();
    const servers=(await status.json()).servers||{};
    const chosen=site || (active(servers.pennsylvania)?'pennsylvania':active(servers.georgia)?'georgia':null);
    const mission=servers[chosen];
    if(!chosen||!active(mission)){
      clearCampaign('No active Foothold campaign');return;
    }
    knownMission=mission;
    $('server-label').textContent=serverName(chosen).toUpperCase()+' / DCS WORLD';
    const identityChanged=!data||missionKey(data.mission)!==missionKey(mission.mission)||data.site!==chosen;
    if(identityChanged)clearCampaign(mission.mission);
    $('campaign-title').textContent=mission.mission;
    $('terrain-label').textContent=mission.terrain||'';
    const res=await fetch('/api/campaign?server='+chosen,{cache:'no-store',signal:AbortSignal.timeout(9000)});
    if(!res.ok)throw Error();
    const next=await res.json();
    if(missionKey(next.mission)!==missionKey(mission.mission) || (mission.terrain && next.terrain!==mission.terrain))throw Error();
    const first=!data;
    data={...next,site:chosen};
    $('campaign-title').textContent=data.mission;
    $('terrain-label').textContent=data.terrain;
    offline=false;
    if(first)fit();
    render();
  }catch{
    offline=true;
    // A failed status check must not show an obsolete campaign as current.
    clearCampaign(knownMission?.mission||'Campaign feed unavailable');
    if(knownMission)$('terrain-label').textContent=knownMission.terrain||'';
  }finally{pending=false;}
}
$('fit').onclick=()=>{selected=null;fit();draw()};
$('query').oninput=directory;
for(const id of ['links','names','inactive']) $(id).onchange=draw;
map.on('moveend',draw);
refresh();
setInterval(refresh,10000);
initEnglishBasemap();

