import assert from 'node:assert/strict';
import fs from 'node:fs';
import {execFileSync} from 'node:child_process';

// Only explicitly reviewed photographs may enter the public catalog.
export async function publish({root,work,places,catalog,save,read,sha}) {
  const approved=read(work+'approved.json');
  const rows=read(work+'review.json');
  const file=root+'Database/mapillary_places.json';
  const prior=read(file), additions=[];
  const used=new Set(catalog.flatMap(x=>x.photos.map(p=>String(p.page))));
  for(const [key,ids] of Object.entries(approved)) {
    const p=places.find(x=>x.external_id===key && !x.protected);
    assert(p && Array.isArray(ids) && [1,2].includes(ids.length),'Check approval for '+key);
    const photos=ids.map((id,i)=>{
      assert(typeof id==='string' && /^\d+$/.test(id) && !used.has(id));
      used.add(id);
      const rec=rows[key]?.photos.find(f=>f.id===id);
      assert(rec?.author && rec.sha256===sha(fs.readFileSync(work+id+'.jpg')));
      const source='https://www.mapillary.com/app/?pKey='+id;
      return {file:key+'_'+(i+1)+'.jpg',page:id,capturedAt:rec.date,title:p.name,author:rec.author,license:'CC BY-SA 4.0',
        terms:'https://creativecommons.org/licenses/by-sa/4.0/',source,url:source,sha256:rec.sha256};
    });
    additions.push({external_id:key,name:p.name,city:p.city,photos});
  }
  assert(additions.length);
  save(work+'pending.json',additions);
  execFileSync(process.execPath,['Database/commons_pilot.mjs','fetch'],{cwd:root,stdio:'inherit',env:{
    ...process.env,COMMONS_REVIEW_CACHE:work,MAPILLARY_PENDING:'1'}});
  assert.deepEqual(read(file),prior);
  save(file,[...prior,...additions]);
  console.log('Published',additions.length);
}
