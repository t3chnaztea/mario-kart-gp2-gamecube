// SPDX-License-Identifier: GPL-2.0-only
import {variantKey} from './engine.mjs?v=6';
const $=id=>document.getElementById(id);
let file=null,worker=null,urls=[];
function clearResults() {
  for(const url of urls) URL.revokeObjectURL(url);
  urls=[]; $('result').hidden=true;
  $('download').removeAttribute('href'); $('receipt').removeAttribute('href');
  $('progress').value=0; $('progress').hidden=true; status('');
}
function status(text,error=false) { $('status').textContent=text; $('status').hidden=!text; $('status').classList.toggle('error',error); }
function selectFile(next) {
  if(worker) return;
  clearResults(); $('progress').value=0; $('progress').hidden=true; file=next || null;
  $('file-name').textContent=file ? file.name : 'Choose ISO';
  const valid=file && file.size===503316480;
  $('run').disabled=!valid;
  status(file && !valid ? 'Wrong image size. Use the supported USA dump.' : '',file && !valid);
}
function stop() {
  worker?.terminate(); worker=null;
  $('image').disabled=false; $('dropzone').disabled=false; $('cancel').hidden=true; $('options').disabled=false;
  $('run').disabled=!file || file.size!==503316480;
  $('run').textContent='Patch';
}
function downloadURL(blob) { const url=URL.createObjectURL(blob); urls.push(url); return url; }
$('image').addEventListener('change',()=>selectFile($('image').files[0]));
$('dropzone').addEventListener('click',()=>{if(!worker)$('image').click();});
for(const event of ['dragenter','dragover']) $('dropzone').addEventListener(event,e=>{e.preventDefault();if(!worker)$('dropzone').classList.add('dragging');});
for(const id of ['opt-doubledash','opt-prompts','opt-memcard']) $(id).addEventListener('change',clearResults);
for(const event of ['dragleave','drop']) $('dropzone').addEventListener(event,e=>{e.preventDefault();$('dropzone').classList.remove('dragging');});
$('dropzone').addEventListener('drop',e=>{
  if(worker) return;
  if(e.dataTransfer.files.length!==1) { selectFile(null); status('Choose one USA disc image.',true); return; }
  selectFile(e.dataTransfer.files[0]);
});
$('cancel').addEventListener('click',()=>{stop();clearResults();$('progress').value=0;$('progress').hidden=true;status('Cancelled.');});
$('patch-form').addEventListener('submit',async e=>{
  e.preventDefault(); if(!file || worker) return;
  clearResults(); $('run').disabled=true; $('image').disabled=true; $('dropzone').disabled=true; $('cancel').hidden=false;
  const options={layout:$('opt-doubledash').checked?'doubledash':'arcade',prompts:$('opt-prompts').checked,memcard:$('opt-memcard').checked};
  $('options').disabled=true;
  $('run').textContent='Patching'; $('progress').value=0; $('progress').hidden=false; status('Loading patch');
  let active;
  try { active=new Worker('./worker.mjs?v=6',{type:'module'}); }
  catch { stop();status('This browser couldn’t start the patcher. Try a current desktop browser.',true);return; }
  worker=active;
  active.onerror=()=>{if(worker!==active)return;stop();status('The patcher stopped. Reload the page and try again in a desktop browser.',true);};
  try {
    const response=await fetch('./recipe.json');
    if(!response.ok) throw new Error('The patch package couldn’t load. Reload the page and try again.');
    const recipe=await response.json();
    if(worker!==active) return;
    active.onmessage=({data})=>{
      if(worker!==active) return;
      if(data.type==='progress') {
        $('progress').value=data.value;
        status(`${data.label} (${Math.floor(data.value)}%)`);
      } else if(data.type==='error') { stop();status(data.message,true); }
      else if(data.type==='complete') {
        stop(); $('progress').value=100;
        $('download').href=downloadURL(data.output);
        const key=variantKey(options);
        const expected=key==='arcade'?recipe.output:recipe.outputs[key];
        const receipt={inputSha256:recipe.input.sha256,outputSha256:expected.sha256,outputBytes:data.output.size,
          options:{controls:options.layout,buttonPrompts:options.prompts,memoryCard:options.memcard},consoleTested:key==='arcade'};
        $('receipt').href=downloadURL(new Blob([JSON.stringify(receipt,null,2)+'\n'],{type:'application/json'}));
        $('result').hidden=false; status('Done.'); $('result').focus();
      }
    };
    active.postMessage({file,recipe,options});
  } catch(error) { if(worker===active){stop();status(error.message,true);} }
});
window.addEventListener('beforeunload',e=>{if(worker){e.preventDefault();e.returnValue='';}});
