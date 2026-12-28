import fs from 'node:fs';
import {setTimeout as sleep} from 'node:timers/promises';
import {pool} from './mapillary_scan.mjs';
import {graph,readThumbnail} from './mapillary_api.mjs';

export async function download({work,token,save,read,sha,results}) {
  const rows=Object.values(results).sort((a,b)=>Number(a.protected)-Number(b.protected)||a.priority-b.priority);
  // Round-robin candidate rank to give every venue a chance at a first photo.
  const ids=[...new Set([0,1,2].flatMap(i=>rows.map(p=>p.options[i]?.id).filter(Boolean)))];
  const metadata=new Map(),missing=[];
  for(const id of ids){
    const path=work+id+'.jpg';
    if(fs.existsSync(path) && fs.existsSync(path+'.json'))metadata.set(id,read(path+'.json'));
    else missing.push(id);
  }
  function checkpoint(){
    save(work+'review.json',Object.fromEntries(rows.map(({options,...p})=>[p.external_id,
      {...p,photos:options.filter(f=>metadata.has(f.id)).map(f=>({...f,...metadata.get(f.id)}))}])));
  }
  console.log('Targets with camera matches',rows.filter(p=>p.options.length).length,'frames',ids.length,'to fetch',missing.length);
  const batches=[];
  for(let i=0;i<missing.length;i+=24)batches.push(missing.slice(i,i+24));
  let done=0;
  await pool(batches,2,async keys=>{
    const r=await graph('images',{fields:'id,creator,thumb_1024_url',image_ids:keys.join(',')},token);
    if(!Array.isArray(r.data))throw Error('Invalid image response');
    await pool(r.data,3,async f=>{
      if(!keys.includes(f.id)||!f.creator?.username||!f.thumb_1024_url)return;
      const path=work+f.id+'.jpg';
      let asset;
      try {asset=await readThumbnail(f)}catch(e){
        if(e.message.includes('rate limit'))throw e;
        console.log('Skipped unavailable image',f.id);
        return;
      }
      if(!asset)return;
      const meta={author:asset.author,sha256:sha(asset.b)};
      if(!fs.existsSync(path))fs.writeFileSync(path,asset.b,{flag:'wx'});
      else if(sha(fs.readFileSync(path))!==meta.sha256)throw Error('Conflicting cached image '+f.id);
      save(path+'.json',meta);
      metadata.set(f.id,meta);
      await sleep(180);
    });
    checkpoint();
    if(++done%5===0)console.log('Files checked',metadata.size);
  });
  checkpoint();
  console.log('Candidates saved for review',metadata.size);
}
