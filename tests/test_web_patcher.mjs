// SPDX-License-Identifier: GPL-2.0-only
// Run with node tests/test_web_patcher.mjs [--integration]. Synthetic bytes only.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {openAsBlob} from 'node:fs';
import {readFile as read} from 'node:fs/promises';
import {SHA256,hashBlob} from '../web/sha256.mjs';
import {patchImage} from '../web/engine.mjs';

const native=bytes=>createHash('sha256').update(bytes).digest('hex');
for(const length of [0,3,55,56,63,64,65,127,128,129,1000000]) {
  const bytes=Uint8Array.from({length},(_,i)=>(i*37+11)&255);
  for(const chunk of [1,17,4095]) {
    const hash=new SHA256();
    for(let i=0;i<bytes.length;i+=chunk) hash.update(bytes.subarray(i,i+chunk));
    assert.equal(hash.hex(),native(bytes),`length ${length}, chunk ${chunk}`);
  }
  assert.equal(await hashBlob(new Blob([bytes])),native(bytes));
}
assert.equal(new SHA256().update(new TextEncoder().encode('abc')).hex(),'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
console.log('PASS: incremental SHA-256 matches Node crypto across padding and chunk boundaries');

const source=new Uint8Array(0x3000), v=new DataView(source.buffer);
const put=(offset,n)=>v.setUint32(offset,n);
put(0x1c,0xc2339f3d);put(0x420,0x2440);
put(0x2440,0x100);put(0x2440+0x48,0x80004000);put(0x2440+0x90,0x40);
put(0x2540,0x12345678);
const part=bytes=>({bytes:bytes.length,sha256:native(bytes),base64:Buffer.from(bytes).toString('base64')});
const recipe={format:1,input:{bytes:source.length,sha256:native(source)},
  shim:{...part(new Uint8Array([1,2,3,4])),runtimeBytes:256},loader:part(new Uint8Array([5,6,7,8])),
  patches:[{space:'image',address:0x420,original_word:0x2440,new_word:source.length},
    {space:'dol',address:0x80004000,original_word:0x12345678,new_word:0x87654321}],
  output:{bytes:0x3280,sha256:''}};
// Construct the expected result separately, including the new text section.
const expected=new Uint8Array(0x3280);expected.set(source);
const outView=new DataView(expected.buffer), dolAt=source.length;
outView.setUint32(0x420,dolAt);
expected.set(source.subarray(0x2440,0x2580),dolAt);
outView.setUint32(dolAt+4,0x140);outView.setUint32(dolAt+0x4c,0x806f0000);outView.setUint32(dolAt+0x94,0x120);
outView.setUint32(dolAt+0x100,0x87654321);
expected.set([5,6,7,8],dolAt+0x140);expected.set([1,2,3,4],dolAt+0x240);
// Appended executable ends at 0x3260, not a full sector boundary.
recipe.output.bytes=0x3260;recipe.output.sha256=native(expected.subarray(0,0x3260));
const file=new Blob([source]);
assert.equal(await hashBlob(await patchImage(file,recipe)),recipe.output.sha256);
assert.deepEqual(new Uint8Array(await file.arrayBuffer()),source);
await assert.rejects(()=>patchImage(new Blob(['wrong']),recipe),/Wrong file size/);
const badSource=source.slice();badSource[2]=1;
await assert.rejects(()=>patchImage(new Blob([badSource]),recipe),/checksum doesn’t match/);
const badWord=structuredClone(recipe);badWord.patches[1].original_word=0;
await assert.rejects(()=>patchImage(file,badWord),/original instruction/);
const badShim=structuredClone(recipe);badShim.shim.base64='AAAAAA==';
await assert.rejects(()=>patchImage(file,badShim),/package failed its checksum/);
const badOutput=structuredClone(recipe);badOutput.output.sha256='0'.repeat(64);
await assert.rejects(()=>patchImage(file,badOutput),/finished image failed verification/);
const duplicate=structuredClone(recipe);duplicate.patches.push(duplicate.patches[0]);
await assert.rejects(()=>patchImage(file,duplicate),/duplicate patch/);
console.log('PASS: browser engine builds the synthetic disc and rejects wrong input, changed instructions, corrupt payload, duplicate patches and wrong output');

if(process.argv.includes('--integration')) {
  const actualRecipe=JSON.parse(await read(new URL('../build/web-patcher/recipe.json',import.meta.url),'utf8'));
  const original=await openAsBlob(new URL('../private/GGPE02.iso',import.meta.url));
  const output=await patchImage(original,actualRecipe);
  assert.equal(output.size,508622464);
  assert.equal(await hashBlob(output),'abce4165b54e8e9c7ee7f8d509f2ea348fcbe1dc41d1c5d90a381b9036d4311d');
  console.log('PASS: real USA dump produces the accepted 508622464-byte GameCube image with SHA-256 abce4165b54e8e9c7ee7f8d509f2ea348fcbe1dc41d1c5d90a381b9036d4311d');
}
