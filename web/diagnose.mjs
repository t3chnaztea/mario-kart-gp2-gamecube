// SPDX-License-Identifier: GPL-2.0-only
// Input diagnosis for the browser patcher. Wraps the shared catalog in patcher-errors.js.
// The engine still does the authoritative size and checksum checks; this only explains failures.
import './patcher-errors.js?v=7';
const P=globalThis.PatcherErrors;
export const VERSION='web-7';
export const HEAD_BYTES=0x10000;
const REPO='t3chnaztea/mario-kart-gp2-gamecube';
export const TROUBLESHOOTING=`https://github.com/${REPO}/blob/main/README.md`;
const RELEASE='Mario Kart Arcade GP 2 (USA, GGPE02)';
// The input is a decrypted Triforce NAND image, not a disc dump. People compare it by MD5, so the
// catalog quotes size, MD5 and CRC32. SHA-1 (fa4649e89171062ebd987425e48f2b4821276819) is left out
// on purpose: the catalog would quote it in place of the MD5.
const ACCEPTED_LABEL='Mario Kart Arcade GP 2 (GGPE02) 480 MiB image';
const PINNED_SHA256='a7aba11a4fcb8c03dd3dcc529c07184a6bffe04201c958f3b388fed6bcfc642f', PINNED_CRC32='52adc357';
// Every option build is checked in Dolphin only. The all-off build is the one tested on a GameCube.
export const OPTION_LABELS={layout:'Double Dash controls',prompts:'GameCube button prompts',memcard:'Memory card support'};

export function betaNames({layout='arcade',prompts=false,memcard=false}={}) {
  const names=[];
  if(layout==='doubledash') names.push(OPTION_LABELS.layout);
  if(prompts) names.push(OPTION_LABELS.prompts);
  if(memcard) names.push(OPTION_LABELS.memcard);
  return names;
}
export const betaWarning=options=>P.betaWarning(betaNames(options),'Dolphin');

function variantLabel(key) {
  if(key==='arcade') return 'patched build with default options';
  const [layout,...rest]=key.split('+');
  return 'patched build with '+betaNames({layout,prompts:rest.includes('prompts'),memcard:rest.includes('memcard')}).join(' and ');
}

// recipe: the served recipe.json (input, output, outputs). Pins come from it, never from the page.
export function configureFromRecipe(recipe) {
  const patched=[{label:variantLabel('arcade'),bytes:recipe.output.bytes,sha256:recipe.output.sha256}];
  for(const [key,out] of Object.entries(recipe.outputs||{})) patched.push({label:variantLabel(key),bytes:out.bytes,sha256:out.sha256});
  return P.configure({project:'mario-kart-gp2-gamecube',version:VERSION,repo:REPO,troubleshootingUrl:TROUBLESHOOTING,
    release:RELEASE,redump:null,
    accepted:[{label:ACCEPTED_LABEL,bytes:recipe.input.bytes,md5:recipe.input.md5,sha256:recipe.input.sha256,
      ...(recipe.input.sha256===PINNED_SHA256?{crc32:PINNED_CRC32}:{})}],
    patched,known:[],headerIds:['GGPE02'],extensions:['iso','gcm']});
}

const patchedSize=size=>P.config.patched.some(p=>p.bytes===size);

// Repo-specific rewrites of catalog results.
function adjust(error,input) {
  if(!error) return error;
  // This patcher takes one ISO. The catalog's sheet fix talks about BIN files.
  if(error.code==='SHEET_ONLY') return {...error,code:'WRONG_FILE',title:`That's a ${error.detected.label}, not a GameCube disc image.`,
    detail:'This patcher takes one .iso or .gcm file.',next:'Use your own clean dump.',help:`${TROUBLESHOOTING}#wrong-file`};
  // Right size and header for our output but no known hash: patched by another version or with other options.
  if(error.code==='TOO_LARGE' && input.sha256 && patchedSize(input.size) && P.headerId(input.head)==='GGPE02')
    return {...error,code:'ALREADY_PATCHED',title:'This looks already patched.',
      detail:`It's ${input.size.toLocaleString('en-US')} bytes with the GGPE02 header, the size of this patcher's output, but it doesn't match a build from this version.`,
      next:'Run the patcher on your clean original instead.',help:`${TROUBLESHOOTING}#already-patched`};
  return error;
}

export const check=input=>adjust(P.check(input),input);

// Before hashing. Returns {error, head, hash}: hash is true when the caller should hash the file
// to tell an already patched image apart from a wrong one.
export async function inspect(file) {
  const head=new Uint8Array(await file.slice(0,HEAD_BYTES).arrayBuffer());
  const input={name:file.name,size:file.size,head};
  const error=check(input);
  const hash=!!error && error.code==='TOO_LARGE' && patchedSize(file.size) && P.headerId(head)==='GGPE02';
  return {error,head,hash};
}

// After hashing (on pick for patched-size files, or after the worker reports a checksum mismatch).
export function afterHash(file,head,sha256) {
  return check({name:file.name,size:file.size,head,sha256});
}

// data: the worker's {type:'error', name, message, sha256?} message.
export function fromWorkerError(data,file,head) {
  if(data.sha256 && file && head) {
    const error=afterHash(file,head,data.sha256);
    if(error) return error;
  }
  const raw=Object.assign(new Error(data.message||'Unknown error'),{name:data.name||'Error'});
  return P.fromException(raw,{size:file?.size,sha256:data.sha256});
}

export const fromException=(error,ctx)=>P.fromException(error,ctx);
// The patcher needs File, Blob and module workers. It hashes in JS, so Web Crypto and WebAssembly don't matter.
export function browserCheck(g=globalThis) {
  return P.browserCheck({navigator:g.navigator,File:g.File,Blob:g.Blob,Worker:g.Worker,crypto:{subtle:true},WebAssembly:{}});
}
export const render=(error,el,ctx)=>P.render(error,el,ctx);
export const install=(el,onError,ctx)=>P.install(el,onError,ctx);
