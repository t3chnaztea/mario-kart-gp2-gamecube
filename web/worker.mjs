// SPDX-License-Identifier: GPL-2.0-only
import {patchImage} from './engine.mjs?v=3';
self.onmessage=async ({data:{file,recipe}})=>{
  try {
    const output=await patchImage(file,recipe,(label,value)=>postMessage({type:'progress',label,value}));
    postMessage({type:'complete',output});
  } catch(error) { postMessage({type:'error',message:error.message}); }
};
