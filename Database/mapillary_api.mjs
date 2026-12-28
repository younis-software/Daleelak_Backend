import {setTimeout as wait} from 'node:timers/promises';
import assert from 'node:assert/strict';
import sharp from 'sharp';

export async function graph(path, params, token) {
  if (!token) throw Error('MAPILLARY_ACCESS_TOKEN missing in .env. Discovery requires a client token.');
  assert(/^(images|\d+)$/.test(path));
  const url = new URL('https://graph.mapillary.com/' + path);
  url.search = new URLSearchParams(params);
  for (const delay of [2, 5, 10]) {
    const res = await fetch(url, {headers:{Authorization:'OAuth ' + token}, redirect:'error', signal:AbortSignal.timeout(25000)});
    const json = await res.json().catch(()=>null);
    if (json?.error?.code === 190 || [401,403].includes(res.status)) throw Error('Mapillary authorization failed. Check client token and read access.');
    if (res.ok && json && !json.error) return json;
    if (res.status !== 429 && res.status < 500) throw Error('Mapillary request failed: HTTP ' + res.status);
    const retry = Number(res.headers.get('retry-after')) || delay;
    if (retry > 120) throw Error('Mapillary rate limit. Resume after ' + retry + ' seconds.');
    await wait(retry*1000);
  }
  throw Error('Mapillary temporarily unavailable. Rerun to resume.');
}

// Resolve expiring CDN links only when needed. Never save the link or pass credentials to the CDN.
export async function imageBytes(id, token) {
  const data = await graph(id,{fields:'id,thumb_1024_url,creator'},token);
  if (String(data.id)!==id || !data.thumb_1024_url || !data.creator?.username) return null;
  return readThumbnail(data);
}
export async function readThumbnail(data){
  const url = new URL(data.thumb_1024_url);
  assert(url.protocol==='https:' && /\.(fbcdn\.net|mapillary\.com|fbsbx\.com)$/.test(url.hostname));
  const r = await fetch(url,{signal:AbortSignal.timeout(25000),redirect:'error'});
  if (r.status===429)throw Error('Thumbnail rate limit. Wait before resuming.');
  if (!r.ok || !/^image\/jpeg/.test(r.headers.get('content-type')||'')) return null;
  const b = Buffer.from(await r.arrayBuffer());
  if (b.length>12e6 || b[0]!==255 || b[1]!==216) return null;
  const img = sharp(b,{failOn:'warning',limitInputPixels:25000000});
  const meta = await img.metadata();
  if (meta.width<250 || meta.height<220) return null;
  await img.raw().toBuffer();
  return {b, author:data.creator.username};
}

export function candidates(p, frames) {
  const matches = [];
  for(const f of frames) {
    const [lon,lat] = f.geometry?.coordinates || [];
    if(!/^\d+$/.test(f.id) || f.is_pano || ![lon,lat,f.compass_angle].every(Number.isFinite)) continue;
    const y=(p.latitude-lat)*111195;
    const x=(p.longitude-lon)*111195*Math.cos(lat*Math.PI/180);
    const d=Math.hypot(x,y), angle=Math.abs((Math.atan2(x,y)*180/Math.PI-f.compass_angle+540)%360-180);
    if(d<3 || d>70 || angle>48) continue;
    matches.push({id:String(f.id),meters:Math.round(d),angle:Math.round(angle),date:f.captured_at,score:d+angle*.75});
  }
  return matches.sort((a,b)=>a.score-b.score).slice(0,3);
}
