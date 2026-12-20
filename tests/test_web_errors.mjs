// SPDX-License-Identifier: GPL-2.0-only
// Bad-input errors through the patcher's real path: web/diagnose.mjs on pick, web/worker.mjs and
// web/engine.mjs at patch time. Run with node tests/test_web_errors.mjs. Synthetic bytes only.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';

const posted=[];
globalThis.self=globalThis; globalThis.postMessage=m=>posted.push(m);
await import('../web/worker.mjs?v=7');
const worker=self.onmessage;
const D=await import('../web/diagnose.mjs?v=7');

const sha=b=>createHash('sha256').update(b).digest('hex');
const md5=b=>createHash('md5').update(b).digest('hex');
const str=s=>Array.from(s,c=>c.charCodeAt(0));
const said=e=>`${e.title} ${e.detail} ${e.next}`;

// The real pins, read from the build script that writes recipe.json.
const build=await readFile(new URL('../tools/build-web-patcher.py',import.meta.url),'utf8');
const pins=JSON.parse(execFileSync('python3',['-c',`
import ast,json,re,sys
src=open(sys.argv[1]).read();t=ast.parse(src);v={}
for n in t.body:
  if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id in('INPUT_SHA','OUTPUT_SHA','OUTPUTS'):
    v[n.targets[0].id]=ast.literal_eval(n.value)
v['MD5']=re.search(r'EXPECTED_MD5 = "([0-9a-f]{32})"',open(sys.argv[2]).read()).group(1)
print(json.dumps(v))`,new URL('../tools/build-web-patcher.py',import.meta.url).pathname,new URL('../tools/inspect_image.py',import.meta.url).pathname],{encoding:'utf8'}));
assert.ok(build.includes("'diagnose.mjs', 'patcher-errors.js'"),'build script stages the catalog');
const real={input:{bytes:503316480,sha256:pins.INPUT_SHA,md5:pins.MD5},output:{bytes:508657664,sha256:pins.OUTPUT_SHA},outputs:pins.OUTPUTS};
assert.equal(real.input.md5,'70f261a2f10d00c7d77b4fd13307843a');
const cfg=D.configureFromRecipe(real);
assert.equal(cfg.accepted[0].bytes,503316480);
assert.equal(cfg.patched.length,8,'default build plus seven option builds');
assert.deepEqual(cfg.headerIds,['GGPE02']);
assert.equal(cfg.redump,null);
assert.equal(cfg.accepted[0].crc32,'52adc357');
assert.equal(cfg.accepted[0].sha1,undefined,'no SHA-1, so the text quotes the MD5');
assert.equal(cfg.accepted[0].label,'Mario Kart Arcade GP 2 (GGPE02) 480 MiB image');
{const e=D.check({name:'gp2.iso',size:503316480,head:(()=>{const b=new Uint8Array(0x10000);b.set([71,71,80,69,48,50]);new DataView(b.buffer).setUint32(0x1c,0xc2339f3d);return b;})(),sha256:'2'.repeat(64)});
 assert.equal(e.code,'CHECKSUM_MISMATCH');
 assert.match(e.detail,/480 MiB image: 503,316,480 bytes, MD5 70f261a2f10d00c7d77b4fd13307843a, CRC32 52adc357/);}

// A fake File: the real size, but only the first bytes exist. Sizes above 2 GiB are not needed.
const fake=(name,size,bytes)=>({name,size,slice:(a,b)=>new Blob([bytes.subarray(a,Math.min(b,bytes.length))])});
const disc=(id='GGPE02',extra=[])=>{const b=new Uint8Array(0x10000);b.set(str(id));new DataView(b.buffer).setUint32(0x1c,0xc2339f3d);for(const [o,a] of extra)b.set(a,o);return b;};
const raw=(arr)=>{const b=new Uint8Array(0x10000);b.set(arr);return b;};
const pick=async(name,size,bytes)=>(await D.inspect(fake(name,size,bytes)));

const cases=[
  ['zip','gp2.zip',raw([0x50,0x4b,3,4]),'ARCHIVE',/ZIP archive.*Extract it first.*\.iso and \.gcm/s],
  ['7z','gp2.7z',raw([0x37,0x7a,0xbc,0xaf,0x27,0x1c]),'ARCHIVE',/7-Zip/],
  ['rar','gp2.rar',raw(str('Rar!\x1a\x07\x00')),'ARCHIVE',/RAR/],
  ['rvz','gp2.rvz',raw([...str('RVZ'),1]),'COMPRESSED_IMAGE',/RVZ.*Convert File/s],
  ['gcz','gp2.gcz',raw([0x01,0xc0,0x0b,0xb1]),'COMPRESSED_IMAGE',/GCZ.*Convert File/s],
  ['wia','gp2.wia',raw([...str('WIA'),1]),'COMPRESSED_IMAGE',/WIA/],
  ['ciso','gp2.ciso',raw(str('CISO')),'COMPRESSED_IMAGE',/CISO/],
  ['wbfs','gp2.wbfs',raw(str('WBFS')),'COMPRESSED_IMAGE',/WBFS/],
  ['nkit','gp2.nkit.iso',disc('GGPE02',[[0x200,str('NKIT')]]),'TRIMMED_IMAGE',/ConvertToISO/],
  ['html','gp2.iso',raw(str('<!DOCTYPE html>')),'WRONG_FILE',/web page/],
  ['cue sheet','gp2.cue',raw(str('FILE "gp2.bin" BINARY')),'WRONG_FILE',/CUE sheet, not a GameCube disc image.*one \.iso or \.gcm/s],
  ['other game','other.iso',disc('GALE01'),'WRONG_GAME',/GALE01.*GGPE02/s],
];
for(const [label,name,bytes,code,re] of cases) {
  const {error,hash}=await pick(name,503316480,bytes);
  assert.ok(error,label); assert.equal(error.code,code,label); assert.match(said(error),re,label); assert.equal(hash,false,label);
  assert.match(error.help,/README\.md#[a-z-]+$/,label);
}
let r=await pick('gp2.iso',0,new Uint8Array(0)); assert.equal(r.error.code,'EMPTY_FILE');
r=await pick('gp2.iso',459000000,disc()); assert.equal(r.error.code,'TOO_SMALL');
assert.match(r.error.detail,/459,000,000 bytes.*503,316,480 bytes.*MD5 70f261a2f10d00c7d77b4fd13307843a/s);
r=await pick('gp2.iso',1459978240,disc()); assert.equal(r.error.code,'TOO_LARGE'); assert.equal(r.hash,false);
assert.match(r.error.detail,/1,459,978,240 bytes/);
r=await pick('gp2.iso',503316480,disc()); assert.equal(r.error,null,'right size and header: hash next'); assert.equal(r.hash,false);
r=await pick('gp2.gcm',503316480,disc()); assert.equal(r.error,null,'.gcm accepted');
console.log('PASS: on pick: archives, compressed and trimmed images, web page, CUE, other game, empty, too small, too large');

// Already patched (issue #3): our output size and header, so the page hashes it.
r=await pick('friend.iso',508657664,disc()); assert.equal(r.hash,true);
let e=D.afterHash(fake('friend.iso',508657664,disc()),disc(),pins.OUTPUTS['doubledash+prompts+memcard'].sha256);
assert.equal(e.code,'ALREADY_PATCHED'); assert.match(said(e),/Double Dash controls and GameCube button prompts and Memory card support.*Use it directly/s);
e=D.afterHash(fake('friend.iso',508657664,disc()),disc(),pins.OUTPUT_SHA);
assert.equal(e.code,'ALREADY_PATCHED'); assert.match(e.detail,/default options/);
e=D.afterHash(fake('friend.iso',508657664,disc()),disc(),'1'.repeat(64));
assert.equal(e.code,'ALREADY_PATCHED'); assert.match(said(e),/doesn't match a build from this version.*clean original/s);
console.log('PASS: already patched: known option builds by hash, other versions by size and header');

// Patch time, through the real worker and engine with a synthetic recipe.
const source=disc(); const file=new Blob([source]);
const recipe={format:1,input:{bytes:source.length,sha256:sha(source),md5:md5(source)},output:{bytes:1,sha256:'0'.repeat(64)},outputs:{},
  patches:[],shim:{bytes:0,sha256:'',base64:''},loader:{bytes:0,sha256:'',base64:''}};
D.configureFromRecipe(recipe);
const run=async(f,rec)=>{posted.length=0;await worker({data:{file:f,recipe:rec,options:{}}});return posted.at(-1);};
const bad=source.slice(); bad[0x100]=1;
let msg=await run(new Blob([bad]),recipe);
assert.equal(msg.type,'error'); assert.equal(msg.sha256,sha(bad),'worker passes the input hash');
assert.match(msg.message,/checksum doesn’t match/,'engine message unchanged');
e=D.fromWorkerError(msg,new File([bad],'gp2.iso'),bad.subarray(0,0x10000));
assert.equal(e.code,'CHECKSUM_MISMATCH'); assert.match(said(e),new RegExp(`MD5 ${md5(source)}.*Re-dump`,'s'));
// Hash mode used on pick.
posted.length=0; await worker({data:{mode:'hash',file}}); assert.deepEqual(posted.at(-1),{type:'hashed',sha256:sha(source)});
assert.equal(posted.filter(m=>m.type==='progress').at(-1).value,100);
// Engine failure after the input passes: unexpected, with a diagnostic line and no stack.
msg=await run(file,recipe);
assert.equal(msg.type,'error'); assert.equal(msg.sha256,undefined);
e=D.fromWorkerError(msg,file,source);
assert.equal(e.code,'UNEXPECTED'); assert.match(e.detail,/bug on my end/);
assert.match(e.diagnostic,/^mario-kart-gp2-gamecube web-7 \| catalog 1\.0\.0 \| .* \| size 65536 \| err Error: /);
assert.ok(!/\bat .*:\d+:\d+/.test(e.diagnostic),'no stack trace');
assert.match(D.fromException(new Error('x')).diagnostic,/err Error: x/);
// Out of memory inside the worker.
e=D.fromWorkerError({type:'error',name:'RangeError',message:'Array buffer allocation failed'},file,source);
assert.equal(e.code,'OUT_OF_MEMORY'); assert.match(e.next,/Close other tabs/);
e=D.fromWorkerError({type:'error',name:'NotReadableError',message:'The file could not be read'},file,source);
assert.equal(e.code,'FILE_UNREADABLE');
console.log('PASS: at patch time: checksum mismatch, out of memory, unreadable file, unexpected error with diagnostic line');

// Environment and options.
const env=ua=>({navigator:{userAgent:ua},File,Blob,Worker:function(){}});
e=D.browserCheck(env('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile/15E148'));
assert.equal(e.code,'MOBILE_BROWSER'); assert.equal(e.warning,true);
assert.equal(D.browserCheck(env('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/131.0')),null,'desktop passes without Web Crypto or WebAssembly');
assert.equal(D.browserCheck({navigator:{userAgent:'x'},File,Blob}).code,'BROWSER_UNSUPPORTED');
assert.equal(D.betaWarning({}),null,'default options: no warning');
e=D.betaWarning({layout:'doubledash',prompts:true,memcard:true});
assert.equal(e.code,'BETA_OPTIONS'); assert.match(e.detail,/Double Dash controls, GameCube button prompts, Memory card support are only tested in Dolphin/);
assert.match(D.betaWarning({prompts:true}).detail,/GameCube button prompts is only tested in Dolphin/);
console.log('PASS: mobile warning, unsupported browser, beta warning for every option, none for the hardware-tested default');

// The page wires all of this in. Cheap guards against regressions in the glue.
const app=await readFile(new URL('../web/app.mjs',import.meta.url),'utf8');
const html=await readFile(new URL('../web/index.html',import.meta.url),'utf8');
for(const fn of ['inspect(','afterHash(','fromWorkerError(','betaWarning(','browserCheck(','install(']) assert.ok(app.includes(fn),fn);
for(const id of ['id="error"','id="beta"','id="notice"']) assert.ok(html.includes(id),id);
assert.ok(!/opt-[a-z]+" checked/.test(html),'options default off');
assert.ok(!/Wrong image size/.test(app),'old vague message removed');
const text=JSON.stringify([cases,app,html,await readFile(new URL('../web/diagnose.mjs',import.meta.url),'utf8')]);
assert.ok(!/[\u2013\u2014]/.test(text),'no en or em dashes');
assert.ok(!/Re[d]ump/.test(text),'no disc-database wording: this input is a NAND image');
assert.ok(!/archive\.org|vimm|myrient|download (the|a) (game|rom|iso)/i.test(text),'no game sources');
console.log('PASS: page uses the diagnosis path; options default off');
