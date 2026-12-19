'use strict';
const $ = id => document.getElementById(id);
const map = L.map('map', {zoomSnap:0.25,minZoom:5,maxZoom:14}).setView([34.6,35.5],7);
map.attributionControl.setPrefix(false);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
  attribution:'<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a> · Leaflet'
}).addTo(map);
const layer = L.layerGroup().addTo(map);
const sides = [2,1,0,-1];
const labels = ['Blue','Red','Neutral','Inactive'];
const colors = ['#4aaeff','#ff646c','#f4c864','#9baabb'];
const color = z => colors[sides.indexOf(z.side)];
const point = z => [z.lat,z.lon];
let data, selected, offline = false;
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
  $('status').textContent=offline ? (data?'Relay unavailable · Last known save':'Campaign feed unavailable') :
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
async function refresh(){
  try{
    const res=await fetch('/api/campaign',{cache:'no-store',signal:AbortSignal.timeout(9000)});
    if(!res.ok) throw Error();
    const next=await res.json();
    const first=!data;
    data=next;
    offline=false;
    if(first) fit();
    render();
  }catch{
    offline=true;
    health();
  }
}
$('fit').onclick=()=>{selected=null;fit();draw()};
$('query').oninput=directory;
for(const id of ['links','names','inactive']) $(id).onchange=draw;
map.on('moveend',draw);
refresh();
setInterval(refresh,60000);
