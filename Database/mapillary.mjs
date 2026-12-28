import assert from 'node:assert/strict';
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import dotenv from 'dotenv';
import catalog from './commons_catalog.mjs';

const root=fileURLToPath(new URL('../',import.meta.url));
const work=root+'.image-review/';
const env=dotenv.parse(fs.readFileSync(root+'.env'));
const token=(process.env.MAPILLARY_ACCESS_TOKEN || env.MAPILLARY_ACCESS_TOKEN || '').trim();
const mode=process.argv[2] || '--scan';
assert(['--scan','--plan','--publish'].includes(mode));
fs.mkdirSync(work,{recursive:true});
const read=f=>JSON.parse(fs.readFileSync(f,'utf8'));
const save=(file,data)=>{
  const temp=file+'.'+process.pid+'.tmp';
  fs.writeFileSync(temp,JSON.stringify(data,null,2)+'\n',{flag:'wx'});
  fs.renameSync(temp,file);
};
async function main(){
const resp=await fetch('http://127.0.0.1:'+Number(env.PORT||5020)+'/api/places',{redirect:'error'});
assert(resp.ok);
const {data}=await resp.json();
const covered=new Set(catalog.map(p=>p.external_id));
const singles=new Set(read(root+'Database/reviewed_singles.json').map(p=>p.external_id));
const priority=p=>['مطاعم','سينما ومسارح','ملاهي','الأماكن المائية','حدائق','كافيهات','مراكز ثقافية ومعارض','متاحف'].includes(p.category_name_ar)?0:1;
const places=data.filter(p=>['Amman','Maan'].includes(p.city_name_en) && /^osm_(node|way|relation)_\d+$/.test(p.external_id) &&
 ((!p.primary_image && !p.image_url && !p.images?.length && !covered.has(p.external_id)) ||
 (singles.has(p.external_id) && p.photo_credits?.length===1)))
 .map(p=>({id:p.place_id,external_id:p.external_id,name:p.name_ar,city:p.city_name_en,category:p.category_name_ar,
  latitude:Number(p.latitude),longitude:Number(p.longitude),priority:priority(p),protected:covered.has(p.external_id)}))
 .sort((a,b)=>Number(a.protected)-Number(b.protected)||a.priority-b.priority||a.id-b.id);
assert(places.length && new Set(places.map(p=>p.external_id)).size===places.length);
const groups=new Map();
for(const p of places) {
  assert(p.latitude>28 && p.latitude<34 && p.longitude>34 && p.longitude<40);
  const x=Math.floor(p.longitude*100)/100, y=Math.floor(p.latitude*100)/100;
  const box=[x-.001,y-.001,x+.011,y+.011].map(n=>n.toFixed(3)).join(',');
  if(!groups.has(box))groups.set(box,[]);
  groups.get(box).push(p);
}
save(work+'plan.json',places);
console.log({targets:places.length,alreadySupplied:places.filter(p=>p.protected).length,boxes:groups.size});
if(mode==='--plan')return;
const sha=b=>createHash('sha256').update(b).digest('hex');
if(mode==='--publish') {
  const {publish}=await import('./mapillary_publish.mjs');
  await publish({root,work,places,catalog,save,read,sha});
  return;
}
if(!token){console.error('Set MAPILLARY_ACCESS_TOKEN in Daleelak_Backend/.env to start the Mapillary scan.');process.exitCode=2;return}
const {scan}=await import('./mapillary_scan.mjs');
const results=await scan({groups,work,token,save,read});
if(process.env.MAPILLARY_INDEX_ONLY==='1')return;
const {download}=await import('./mapillary_download.mjs');
await download({work,token,save,read,sha,results});
}
await main();
