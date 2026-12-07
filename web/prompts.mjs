// SPDX-License-Identifier: GPL-2.0-only
// GameCube button prompts. Mirrors tools/prompts.py and tools/tpl.py byte for byte.
// The player's dump supplies every original texture; the package holds only this
// project's own overlays, rectangles and messages.
import pako from './vendor/pako.esm.mjs';
const BLOCK={0:[8,8],1:[8,4],2:[8,4],3:[4,4],4:[4,4],5:[4,4],6:[4,4],8:[8,8],9:[8,4],10:[4,4],14:[8,8]};
const blockBytes=fmt=>fmt===6?64:32;
const u16=(b,at)=>(b[at]<<8)|b[at+1];
const u32=(b,at)=>((b[at]<<24)>>>0)+(b[at+1]<<16)+(b[at+2]<<8)+b[at+3];
const setU32=(b,at,v)=>{b[at]=v>>>24;b[at+1]=(v>>>16)&255;b[at+2]=(v>>>8)&255;b[at+3]=v&255;};
const div=(a,b)=>Math.floor(a/b);
const c565=v=>[div(((v>>11)&31)*255,31),div(((v>>5)&63)*255,63),div((v&31)*255,31),255];
const c5a3=v=>v&0x8000?[div(((v>>10)&31)*255,31),div(((v>>5)&31)*255,31),div((v&31)*255,31),255]
  :[((v>>8)&15)*17,((v>>4)&15)*17,(v&15)*17,div(((v>>12)&7)*255,7)];

async function inflate(bytes) {
  const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}
export async function unwrap(data) {
  const size=data[0]|(data[1]<<8)|(data[2]<<16)|(data[3]<<24);
  const raw=await inflate(data.subarray(8));
  if(raw.length!==size || data[4]|data[5]|data[6]|data[7]) throw new Error('A texture in the dump is damaged.');
  return raw;
}

// zlib level 9 through pako, which gives the same bytes as zlib 1.2.12 (tests/test_web_prompts.mjs).
export const deflate=raw=>pako.deflate(raw,{level:9});
export function wrap(raw) {
  const body=deflate(raw), out=new Uint8Array(8+body.length);
  out[0]=raw.length&255; out[1]=(raw.length>>8)&255; out[2]=(raw.length>>16)&255; out[3]=(raw.length>>>24)&255;
  out.set(body,8); return out;
}

function images(raw) {
  if(u32(raw,0)!==0x0020af30) throw new Error('A texture in the dump is damaged.');
  const count=u32(raw,4), table=u32(raw,8), list=[];
  for(let i=0;i<count;i++) {
    const header=u32(raw,table+8*i), palette=u32(raw,table+8*i+4);
    const item={height:u16(raw,header),width:u16(raw,header+2),format:u32(raw,header+4),offset:u32(raw,header+8),palette:null};
    if(palette) item.palette={count:u16(raw,palette),format:u32(raw,palette+4),offset:u32(raw,palette+8)};
    list.push(item);
  }
  return list;
}
function locate(item,x,y) {
  const [bw,bh]=BLOCK[item.format], per=div(item.width+bw-1,bw);
  return [item.offset+(div(y,bh)*per+div(x,bw))*blockBytes(item.format),(y%bh)*bw+x%bw];
}
function readPalette(raw,item) {
  const p=item.palette, out=[];
  for(let k=0;k<p.count;k++){const v=u16(raw,p.offset+2*k);out.push(p.format===1?c565(v):c5a3(v));}
  return out;
}
function get(raw,item,x,y,palette) {
  const [at,i]=locate(item,x,y);
  switch(item.format) {
    case 5: return c5a3(u16(raw,at+2*i));
    case 4: return c565(u16(raw,at+2*i));
    case 6: return [raw[at+2*i+1],raw[at+32+2*i],raw[at+33+2*i],raw[at+2*i]];
    case 9: return palette[raw[at+i]];
    case 2: {const v=raw[at+i]; return [(v&15)*17,(v&15)*17,(v&15)*17,(v>>4)*17];}
  }
  throw new Error('Unsupported texture format.');
}
const q=(v,levels)=>div(v*levels+127,255);
function nearest(palette,r,g,b) {
  let best=-1,index=0;
  palette.forEach(([pr,pg,pb],k)=>{const d=(pr-r)**2+(pg-g)**2+(pb-b)**2;if(best<0||d<best){best=d;index=k;}});
  return index;
}
function put(raw,item,x,y,[r,g,b,a],palette) {
  const [at,i]=locate(item,x,y);
  switch(item.format) {
    case 5: {
      const a3=q(a,7);
      const v=a3===7?0x8000|(q(r,31)<<10)|(q(g,31)<<5)|q(b,31):(a3<<12)|(q(r,15)<<8)|(q(g,15)<<4)|q(b,15);
      raw[at+2*i]=v>>8; raw[at+2*i+1]=v&255; return;
    }
    case 4: {const v=(q(r,31)<<11)|(q(g,63)<<5)|q(b,31); raw[at+2*i]=v>>8; raw[at+2*i+1]=v&255; return;}
    case 6: raw[at+2*i]=a; raw[at+2*i+1]=r; raw[at+32+2*i]=g; raw[at+33+2*i]=b; return;
    case 9: raw[at+i]=nearest(palette,r,g,b); return;
    case 2: {const v=q(a,15); raw[at+i]=(v<<4)|v; return;}
  }
  throw new Error('Unsupported texture format.');
}
function over(top,bottom) {
  const ta=top[3], ba=bottom[3], a=ta+div(ba*(255-ta),255);
  if(a===0) return [0,0,0,0];
  return [0,1,2].map(c=>div(top[c]*ta*255+bottom[c]*ba*(255-ta),a*255)).concat(a);
}
function edit(color,alpha,image,ops,overlays) {
  const citem=images(color)[image], aitem=alpha?images(alpha)[image]:null;
  const palette=citem.format===9?readPalette(color,citem):null;
  const read=(x,y)=>{const c=get(color,citem,x,y,palette);return aitem?[c[0],c[1],c[2],get(alpha,aitem,x,y)[3]]:c;};
  const write=(x,y,rgba)=>{put(color,citem,x,y,rgba,palette);if(aitem)put(alpha,aitem,x,y,rgba);};
  const w=citem.width,h=citem.height;
  for(const op of ops) {
    const [x0,y0]=op.at;
    if(op.op==='clear') {
      const [cw,ch]=op.size, fill=op.fill||[0,0,0,0];
      for(let y=Math.max(0,y0);y<Math.min(h,y0+ch);y++) for(let x=Math.max(0,x0);x<Math.min(w,x0+cw);x++) write(x,y,fill);
    } else if(op.op==='blit') {
      const {width:ow,height:oh,data}=overlays[op.overlay];
      for(let y=0;y<oh;y++) for(let x=0;x<ow;x++) {
        const k=(y*ow+x)*4, px=[data[k],data[k+1],data[k+2],data[k+3]], tx=x0+x, ty=y0+y;
        if(px[3] && tx>=0 && tx<w && ty>=0 && ty<h) write(tx,ty,over(px,read(tx,ty)));
      }
    } else throw new Error('The patch package is invalid.');
  }
}
export async function decodeOverlays(package_) {
  const out={};
  for(const [name,o] of Object.entries(package_.overlays)) {
    const data=await inflate(Uint8Array.from(atob(o.zlib),c=>c.charCodeAt(0)));
    if(data.length!==o.width*o.height*4) throw new Error('The patch package is incomplete.');
    out[name]={width:o.width,height:o.height,data};
  }
  return out;
}
// readFile(name) -> Promise<Uint8Array> of the original file. Returns {name: wrapped bytes}.
export async function replacements(readFile,package_,overlays) {
  overlays=overlays||await decodeOverlays(package_);
  const raws=new Map();
  for(const t of package_.targets) {
    for(const name of [t.file,t.alpha].filter(Boolean))
      if(!raws.has(name)) raws.set(name,new Uint8Array(await unwrap(await readFile(name))));
    edit(raws.get(t.file),t.alpha?raws.get(t.alpha):null,t.image||0,t.ops,overlays);
  }
  const out={};
  for(const name of [...raws.keys()].sort()) out[name]=wrap(raws.get(name));
  return out;
}
function entries(table) {
  const count=u32(table,8), names=count*12, out=new Map();
  for(let i=1;i<count;i++) {
    const word=u32(table,i*12);
    if(word>>>24) continue;
    const at=names+(word&0xffffff), stop=table.indexOf(0,at);
    out.set(String.fromCharCode(...table.subarray(at,stop)),{index:i,offset:u32(table,i*12+4),size:u32(table,i*12+8)});
  }
  return out;
}
const BOARD_SPACE=0x1e000000; // reads at or above this go to the media-board stand-in
// Same rule as tools/prompts.py place(): own slot when it fits, else first padding gap.
export function place(files,sizes) {
  const ordered=[...files].map(([name,e])=>[e.offset,e.index,e.size,name]).sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  const gaps=[], slot=new Map();
  ordered.forEach(([offset,,size,name],k)=>{
    const stop=k+1<ordered.length?ordered[k+1][0]:BOARD_SPACE, start=(offset+size+31)&~31;
    if(stop>start) gaps.push([start,stop]);
    slot.set(name,stop-offset);
  });
  const out=new Map();
  for(const name of Object.keys(sizes).sort()) {
    const need=sizes[name];
    if(need<=slot.get(name)) { out.set(name,files.get(name).offset); continue; }
    const gap=gaps.find(g=>g[1]-g[0]>=need);
    if(!gap) throw new Error('There is no free space for the button prompts.');
    out.set(name,gap[0]); gap[0]=(gap[0]+need+31)&~31;
  }
  return out;
}
// Write edited files into a finished image and repoint its file table.
export async function applyPrompts(image,package_) {
  const header=new Uint8Array(await image.slice(0,0x440).arrayBuffer());
  const fst=u32(header,0x424), fstSize=u32(header,0x428);
  const table=new Uint8Array(await image.slice(fst,fst+fstSize).arrayBuffer());
  const files=entries(table);
  const readFile=async name=>{const e=files.get(name);if(!e)throw new Error('A game file is missing.');return new Uint8Array(await image.slice(e.offset,e.offset+e.size).arrayBuffer());};
  const edited=await replacements(readFile,package_);
  const where=place(files,Object.fromEntries(Object.entries(edited).map(([n,d])=>[n,d.length])));
  const writes=[[fst,table]];
  for(const [name,data] of Object.entries(edited)) {
    const e=files.get(name), at=where.get(name);
    setU32(table,e.index*12+4,at); setU32(table,e.index*12+8,data.length);
    writes.push([at,data]);
  }
  writes.sort((a,b)=>a[0]-b[0]);
  const parts=[]; let cursor=0;
  for(const [at,data] of writes) {
    if(at<cursor) throw new Error('Button prompt files overlap.');
    parts.push(image.slice(cursor,at),data); cursor=at+data.length;
  }
  parts.push(image.slice(cursor));
  return new Blob(parts,{type:'application/octet-stream'});
}
