// SPDX-License-Identifier: GPL-2.0-only
const $=id=>document.getElementById(id);
let file=null,worker=null,urls=[];
function clearResults() {
  for(const url of urls) URL.revokeObjectURL(url);
  urls=[]; $('result').hidden=true;
  $('download').removeAttribute('href'); $('receipt').removeAttribute('href');
}
function status(text,error=false) { $('status').textContent=text; $('status').classList.toggle('error',error); }
function selectFile(next) {
  if(worker) return;
  clearResults(); $('progress').value=0; file=next || null;
  $('file-name').textContent=file ? file.name : 'Choose a disc image';
  $('file-detail').textContent=file ? `${file.size.toLocaleString('en-US')} bytes` : 'or drop it here';
  const valid=file && file.size===503316480;
  $('run').disabled=!valid;
  status(file ? (valid ? 'Ready. Your file will be checked before patching.' : 'Wrong file size. Choose the original USA ISO: 503,316,480 bytes.') : 'Choose your USA dump to start.',file && !valid);
}
function stop() {
  worker?.terminate(); worker=null;
  $('image').disabled=false; $('cancel').hidden=true;
  $('run').disabled=!file || file.size!==503316480;
  $('run').textContent='Verify and patch';
}
function downloadURL(blob) { const url=URL.createObjectURL(blob); urls.push(url); return url; }
$('image').addEventListener('change',()=>selectFile($('image').files[0]));
for(const event of ['dragenter','dragover']) $('dropzone').addEventListener(event,e=>{e.preventDefault();if(!worker)$('dropzone').classList.add('dragging');});
for(const event of ['dragleave','drop']) $('dropzone').addEventListener(event,e=>{e.preventDefault();$('dropzone').classList.remove('dragging');});
$('dropzone').addEventListener('drop',e=>{
  if(worker) return;
  if(e.dataTransfer.files.length!==1) { selectFile(null); status('Choose one USA disc image.',true); return; }
  selectFile(e.dataTransfer.files[0]);
});
$('cancel').addEventListener('click',()=>{stop();clearResults();$('progress').value=0;status('Cancelled. Your original file is unchanged.');});
$('patch-form').addEventListener('submit',async e=>{
  e.preventDefault(); if(!file || worker) return;
  clearResults(); $('run').disabled=true; $('image').disabled=true; $('cancel').hidden=false;
  $('run').textContent='Building your ISO'; $('progress').value=0; status('Loading the patch package');
  let active;
  try { active=new Worker('./worker.mjs',{type:'module'}); }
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
        const receipt={inputSha256:recipe.input.sha256,outputSha256:recipe.output.sha256,outputBytes:data.output.size,consoleTested:false};
        $('receipt').href=downloadURL(new Blob([JSON.stringify(receipt,null,2)+'\n'],{type:'application/json'}));
        $('result').hidden=false; status('Verified. Save your new ISO below.'); $('result').focus();
      }
    };
    active.postMessage({file,recipe});
  } catch(error) { if(worker===active){stop();status(error.message,true);} }
});
window.addEventListener('beforeunload',e=>{if(worker){e.preventDefault();e.returnValue='';}});
