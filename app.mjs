// SPDX-License-Identifier: GPL-2.0-only
import {variantKey} from './engine.mjs?v=7';
import {configureFromRecipe,inspect,afterHash,fromWorkerError,fromException,browserCheck,betaWarning,render,install} from './diagnose.mjs?v=7';
const $=id=>document.getElementById(id);
let file=null,head=null,ready=false,worker=null,urls=[],pick=0;
const recipeReady=fetch('./recipe.json').then(r=>{
  if(!r.ok) throw new Error(`recipe.json HTTP ${r.status}`);
  return r.json();
}).then(recipe=>{configureFromRecipe(recipe);return recipe;});
recipeReady.catch(()=>{}); // Reported when the player picks a file.
function clearResults() {
  for(const url of urls) URL.revokeObjectURL(url);
  urls=[]; $('result').hidden=true;
  $('download').removeAttribute('href'); $('receipt').removeAttribute('href');
  $('progress').value=0; $('progress').hidden=true; status(''); clearError();
}
function status(text,error=false) { $('status').textContent=text; $('status').hidden=!text; $('status').classList.toggle('error',error); }
function clearError() { $('error').replaceChildren(); $('error').hidden=true; }
function showError(error) { status(''); $('progress').hidden=true; render(error,$('error'),{size:file?.size}); }
function options() { return {layout:$('opt-doubledash').checked?'doubledash':'arcade',prompts:$('opt-prompts').checked,memcard:$('opt-memcard').checked}; }
function updateBeta() {
  const warning=betaWarning(options());
  if(warning) render(warning,$('beta')); else { $('beta').replaceChildren(); $('beta').hidden=true; }
}
function busy(on,label) {
  $('image').disabled=on; $('dropzone').disabled=on; $('cancel').hidden=!on; $('options').disabled=on;
  $('run').disabled=on || !ready; $('run').textContent=label||'Patch';
}
function stop() { worker?.terminate(); worker=null; busy(false); }
function startWorker() {
  try { return new Worker('./worker.mjs?v=7',{type:'module'}); }
  catch(error) { stop(); showError(browserCheck() || fromException(error,{size:file?.size})); return null; }
}
function watch(active,onMessage) {
  worker=active;
  active.onerror=event=>{
    if(worker!==active) return;
    event.preventDefault?.(); stop();
    showError(fromException(event.error || new Error(event.message || 'The patcher worker stopped.'),{size:file?.size}));
  };
  active.onmessage=({data})=>{
    if(worker!==active) return;
    if(data.type==='progress') { $('progress').value=data.value; status(`${data.label} (${Math.floor(data.value)}%)`); }
    else if(data.type==='error') { stop(); showError(fromWorkerError(data,file,head)); }
    else onMessage(data);
  };
}
async function selectFile(next) {
  if(worker) return;
  const seq=++pick;
  clearResults(); file=next || null; head=null; ready=false; $('run').disabled=true;
  $('file-name').textContent=file ? file.name : 'Choose ISO';
  if(!file) return;
  status('Checking file');
  try {
    await recipeReady;
    const result=await inspect(file);
    if(seq!==pick) return;
    head=result.head; status('');
    if(!result.hash) {
      if(result.error) showError(result.error);
      else { ready=true; $('run').disabled=false; }
      return;
    }
    // Patched-size file with our header: hash it to say whether it's our own output.
    const active=startWorker(); if(!active) return;
    busy(true,'Checking'); $('progress').value=0; $('progress').hidden=false;
    watch(active,data=>{
      if(data.type!=='hashed') return;
      stop(); $('progress').hidden=true; status('');
      const error=afterHash(file,head,data.sha256);
      if(error) showError(error); else { ready=true; $('run').disabled=false; }
    });
    active.postMessage({mode:'hash',file});
  } catch(error) { if(seq===pick) { stop(); showError(fromException(error,{size:file?.size})); } }
}
function downloadURL(blob) { const url=URL.createObjectURL(blob); urls.push(url); return url; }
$('image').addEventListener('change',()=>selectFile($('image').files[0]));
$('dropzone').addEventListener('click',()=>{if(!worker)$('image').click();});
for(const event of ['dragenter','dragover']) $('dropzone').addEventListener(event,e=>{e.preventDefault();if(!worker)$('dropzone').classList.add('dragging');});
for(const id of ['opt-doubledash','opt-prompts','opt-memcard']) $(id).addEventListener('change',()=>{if(ready)clearResults();updateBeta();});
for(const event of ['dragleave','drop']) $('dropzone').addEventListener(event,e=>{e.preventDefault();$('dropzone').classList.remove('dragging');});
$('dropzone').addEventListener('drop',e=>{
  if(worker) return;
  if(e.dataTransfer.files.length!==1) { selectFile(null); status('Choose one USA disc image.',true); return; }
  selectFile(e.dataTransfer.files[0]);
});
$('cancel').addEventListener('click',()=>{stop();clearResults();status('Cancelled.');});
$('patch-form').addEventListener('submit',async e=>{
  e.preventDefault(); if(!file || !ready || worker) return;
  clearResults();
  const chosen=options();
  updateBeta();
  const active=startWorker(); if(!active) return;
  worker=active; busy(true,'Patching'); $('progress').value=0; $('progress').hidden=false; status('Loading patch');
  try {
    const recipe=await recipeReady;
    if(worker!==active) return; // Cancelled while loading.
    watch(active,data=>{
      if(data.type!=='complete') return;
      stop(); $('progress').value=100;
      $('download').href=downloadURL(data.output);
      const key=variantKey(chosen);
      const expected=key==='arcade'?recipe.output:recipe.outputs[key];
      const receipt={inputSha256:recipe.input.sha256,outputSha256:expected.sha256,outputBytes:data.output.size,
        options:{controls:chosen.layout,buttonPrompts:chosen.prompts,memoryCard:chosen.memcard},consoleTested:key==='arcade'};
      $('receipt').href=downloadURL(new Blob([JSON.stringify(receipt,null,2)+'\n'],{type:'application/json'}));
      $('result').hidden=false; status('Done.'); $('result').focus();
    });
    active.postMessage({file,recipe,options:chosen});
  } catch(error) { if(worker===active) { stop(); showError(fromException(error,{size:file?.size})); } }
});
window.addEventListener('beforeunload',e=>{if(worker){e.preventDefault();e.returnValue='';}});
install($('error'),()=>stop(),()=>({size:file?.size}));
const env=browserCheck();
if(env) render(env,$('notice'));
updateBeta();
