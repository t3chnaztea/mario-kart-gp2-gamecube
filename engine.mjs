// SPDX-License-Identifier: GPL-2.0-only
import {retailContainer} from './container.mjs';
import {hashBlob} from './sha256.mjs';
import {applyPrompts} from './prompts.mjs';
const SHIM_BASE=0x81760000, LOAD_BASE=0x806f0000, BUDGET=0x40000;
const view = bytes => new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
const word = (bytes,at) => view(bytes).getUint32(at);
const put = (bytes,at,value) => view(bytes).setUint32(at,value);
function check(condition,message) { if (!condition) throw new Error(message); }
const integer = value => Number.isSafeInteger(value) && value >= 0 && value <= 0xffffffff;
function apply(bytes,offset,row) {
  check(Number.isSafeInteger(offset) && offset >= 0 && offset+4 <= bytes.length,'A patch is outside the executable.');
  check(word(bytes,offset)===row.original_word,'An original instruction doesn’t match. Use the supported, unmodified USA dump.');
  put(bytes,offset,row.new_word);
}
async function decode(part) {
  check(typeof part.base64==='string' && integer(part.bytes),'The patch package is incomplete.');
  const bytes=Uint8Array.from(atob(part.base64),c=>c.charCodeAt(0));
  check(bytes.length===part.bytes && await hashBlob(new Blob([bytes]))===part.sha256,'The patch package failed its checksum. Reload the page.');
  return bytes;
}
export const variantKey=({layout='arcade',prompts=false,memcard=false}={})=>layout+(prompts?'+prompts':'')+(memcard?'+memcard':'');
function expectedOutput(recipe,options) {
  const key=variantKey(options);
  if(key==='arcade') return recipe.output;
  check(recipe.outputs?.[key],'This option set is not in the patch package.');
  return recipe.outputs[key];
}
// Build without the final checksum gate. Only tools/variant-hashes.mjs calls this directly.
export async function buildImage(file,recipe,progress=()=>{},options={}) {
  const layout=options.layout||'arcade', prompts=!!options.prompts, memcard=!!options.memcard;
  check(recipe?.format===1 && recipe.input && recipe.output && Array.isArray(recipe.patches),'The patch package is invalid.');
  check(!memcard || Array.isArray(recipe.memcard?.patches),'Memory card support is not in the patch package.');
  const config=memcard?recipe.memcard:recipe;
  check(layout==='arcade' || config.layouts?.[layout],'This controller layout is not in the patch package.');
  check(!prompts || recipe.prompts?.[layout],'Button prompts are not in the patch package.');
  const code=layout==='arcade'?config:config.layouts[layout];
  check(file.size===recipe.input.bytes,'Wrong file size. Choose the unmodified USA ISO: 503,316,480 bytes.');
  progress('Checking ISO',0);
  const inputSha256=await hashBlob(file,n=>progress('Checking ISO',n*44));
  // The page uses error.sha256 to explain the mismatch (already patched, other dump).
  if(inputSha256!==recipe.input.sha256) throw Object.assign(new Error(
    'This isn’t the supported USA dump. Its checksum doesn’t match. Use the original ISO, not a compressed or already patched image.'),{sha256:inputSha256});
  const header=new Uint8Array(await file.slice(0,0x2440).arrayBuffer());
  check(header.length===0x2440 && word(header,0x1c)===0xc2339f3d,'The GameCube disc header is invalid.');
  const oldOffset=word(header,0x420);
  const dolHeader=new Uint8Array(await file.slice(oldOffset,oldOffset+0x100).arrayBuffer());
  check(dolHeader.length===0x100,'The executable header is missing.');
  let dolSize=0;
  const regions=[];
  for(let i=0;i<18;i++) {
    const offset=word(dolHeader,i*4), size=word(dolHeader,0x90+i*4), addr=word(dolHeader,0x48+i*4);
    dolSize=Math.max(dolSize,offset+size);
    if(size) regions.push({offset,size,addr});
  }
  check(dolSize>=0x100 && dolSize<=16*1024*1024 && oldOffset+dolSize<=file.size,'The executable is outside the disc.');
  const original=new Uint8Array(await file.slice(oldOffset,oldOffset+dolSize).arrayBuffer());
  const shim=await decode(code.shim), loader=await decode(code.loader);
  check(shim.length>0 && shim.length<=code.shim.runtimeBytes && code.shim.runtimeBytes<=BUDGET,'The shim exceeds its memory budget.');
  check(loader.length>0 && loader.length<=0x100,'The loader exceeds its reserved space.');
  const payloadSize=(0x100+shim.length+31)&~31;
  check(LOAD_BASE+payloadSize<=0x80700000,'The loader exceeds its loading window.');
  const allRegions=[...regions,{addr:word(dolHeader,0xd8),size:word(dolHeader,0xdc)}];
  for(const {addr,size} of allRegions) if(size) {
    check(!(addr<SHIM_BASE+code.shim.runtimeBytes && SHIM_BASE<addr+size),'The shim overlaps game memory.');
    check(!(addr<LOAD_BASE+payloadSize && LOAD_BASE<addr+size),'The loader overlaps game memory.');
  }
  const offset=(dolSize+31)&~31;
  const dol=new Uint8Array(offset+payloadSize); dol.set(original);
  const imageRows=[], seen=new Set();
  for(const row of prompts?[...config.patches,...recipe.prompts[layout].strings]:config.patches) {
    check(integer(row.address) && integer(row.original_word) && integer(row.new_word),'A patch value is invalid.');
    const key=`${row.space}:${row.address}`;
    check(!seen.has(key),'The package contains a duplicate patch.'); seen.add(key);
    if(row.space==='dol') {
      const section=regions.find(s=>s.addr<=row.address && row.address+4<=s.addr+s.size);
      check(section,'A patch has no executable section.');
      apply(dol,section.offset+row.address-section.addr,row);
    } else if(row.space==='dol_header') {
      check(row.address+4<=0x100,'A header patch is outside the header.'); apply(dol,row.address,row);
    } else if(row.space==='image') {
      check(row.address+4<=file.size,'A disc patch is outside the image.');
      const bytes=new Uint8Array(await file.slice(row.address,row.address+4).arrayBuffer());
      apply(bytes,0,row); imageRows.push({...row,bytes});
    } else throw new Error('This package contains a diagnostic or unknown patch.');
  }
  const slot=Array.from({length:7},(_,i)=>i).find(i=>word(dolHeader,0x90+i*4)===0);
  check(slot!==undefined,'There’s no free executable section.');
  dol.set(loader,offset); dol.set(shim,offset+0x100);
  put(dol,slot*4,offset); put(dol,0x48+slot*4,LOAD_BASE); put(dol,0x90+slot*4,payloadSize);
  const relocation=imageRows.find(r=>r.address===0x420)?.new_word;
  check(integer(relocation) && relocation>=file.size && relocation-file.size<=0x10000,'The executable relocation is invalid.');
  const parts=[]; let cursor=0;
  for(const row of imageRows.sort((a,b)=>a.address-b.address)) {
    check(row.address>=cursor,'Disc patches overlap.');
    parts.push(file.slice(cursor,row.address),row.bytes); cursor=row.address+4;
  }
  parts.push(file.slice(cursor),new Uint8Array(relocation-file.size),dol);
  progress('Patching',48);
  let output=new Blob(parts,{type:'application/octet-stream'});
  if(recipe.banner) output=retailContainer(output,
    new Uint8Array(await output.slice(0x51fc00,0x51fc00+0x4846b).arrayBuffer()),await decode(recipe.banner),{memcard});
  if(prompts) { progress('Drawing button prompts',49); output=await applyPrompts(output,recipe.prompts[layout]); }
  return output;
}
export async function patchImage(file,recipe,progress=()=>{},options={}) {
  const expected=expectedOutput(recipe,options);
  const output=await buildImage(file,recipe,progress,options);
  check(output.size===expected.bytes,'The finished image has the wrong size.');
  check(await hashBlob(output,n=>progress('Checking output',50+n*50))===expected.sha256,
    'The finished image failed verification. No download was created.');
  progress('Done',100);
  return output;
}
