import fs from 'node:fs';
import {setTimeout as sleep} from 'node:timers/promises';
import {graph,candidates} from './mapillary_api.mjs';

export async function pool(items,limit,task){
  const queue=items.values();
  await Promise.all(Array.from({length:limit}, async()=>{for (const item of queue)await task(item)}));
}
export async function scan({groups,work,token,read,save}) {
  let done=0;
  const results={};
  async function box(bbox,places,depth=0) {
    // Avoid downloading whole districts when a cell contains just one venue.
    if (!fs.existsSync(work+'box-'+bbox+'.json')) {
      const [w,s,e,n]=bbox.split(',').map(Number);
      const xs=places.map(p=>p.longitude),ys=places.map(p=>p.latitude);
      bbox=[Math.max(w,Math.min(...xs)-.0008),Math.max(s,Math.min(...ys)-.0007),
        Math.min(e,Math.max(...xs)+.0008),Math.min(n,Math.max(...ys)+.0007)].map(v=>v.toFixed(9)).join(',');
    }
    const path=work+'box-'+bbox+'.json';
    let frames;
    if(fs.existsSync(path))frames=read(path);
    else {
      await sleep(200);
      const r=await graph('images',{fields:'id,geometry,compass_angle,is_pano,captured_at',bbox,limit:2000},token);
      if(!Array.isArray(r.data))throw Error('Unexpected Mapillary search response');
      frames=r.data.map(({id,geometry,compass_angle,is_pano,captured_at})=>({id,geometry,compass_angle,is_pano,captured_at}));
      save(path,frames);
    }
    // Earlier cache entries used a 1,000 image page. Mapillary may omit paging.next.
    if(frames.length<1000 || (depth && frames.length<2000))return frames;
    if(depth>=6)throw Error('Dense Mapillary box requires more subdivision: '+bbox);
    const [w,s,e,n]=bbox.split(',').map(Number),mx=(w+e)/2,my=(n+s)/2;
    const all=new Map(frames.map(f=>[f.id,f]));
    for(const [x,y,X,Y] of [[w,s,mx,my],[mx,s,e,my],[w,my,mx,n],[mx,my,e,n]]){
      const near=places.filter(p=>p.longitude>=x-.0008&&p.longitude<=X+.0008&&p.latitude>=y-.0007&&p.latitude<=Y+.0007);
      if(!near.length)continue;
      const sub=[x,y,X,Y].map(v=>v.toFixed(9)).join(',');
      for(const f of await box(sub,near,depth+1))all.set(f.id,f);
    }
    return [...all.values()];
  }
  await pool([...groups],8,async ([bbox,places])=>{
    const frames=await box(bbox,places);
    for(const p of places)results[p.external_id]={...p,options:candidates(p,frames)};
    if(++done%3===0||done===groups.size)save(work+'options.json',results);
    if(done%25===0)console.log('Areas',done,groups.size,'places',Object.keys(results).length);
  });
  return results;
}
