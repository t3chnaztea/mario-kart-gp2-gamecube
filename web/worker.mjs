// SPDX-License-Identifier: GPL-2.0-only
import {patchImage} from './engine.mjs?v=7';
import {hashBlob} from './sha256.mjs';
self.onmessage=async ({data:{mode='patch',file,recipe,options}})=>{
  try {
    if(mode==='hash') {
      const sha256=await hashBlob(file,n=>postMessage({type:'progress',label:'Checking ISO',value:n*100}));
      postMessage({type:'hashed',sha256});
      return;
    }
    const output=await patchImage(file,recipe,(label,value)=>postMessage({type:'progress',label,value}),options);
    postMessage({type:'complete',output});
  } catch(error) {
    postMessage({type:'error',name:String(error?.name||'Error'),message:String(error?.message??error),sha256:error?.sha256});
  }
};
