// Node 22+. Synthetic checks always; --integration compares the browser and Python outputs on the local dump.
import assert from 'node:assert/strict';
import {readFile, open} from 'node:fs/promises';
import {deflate, wrap, unwrap, replacements, place} from '../web/prompts.mjs';

async function inflateCheck(raw) {
  const back = await unwrap(wrap(raw));
  assert.deepEqual(Buffer.from(back), Buffer.from(raw));
}
const samples = [new Uint8Array(0), Uint8Array.from({length: 70000}, (_, i) => (i * 7) % 13),
  Uint8Array.from({length: 5000}, (_, i) => (i * 2654435761) >>> 24), new Uint8Array(100000)];
for (const s of samples) await inflateCheck(s);
assert.equal(Buffer.from(deflate(Uint8Array.from([1, 2, 3, 1, 2, 3, 1, 2, 3]))).toString('hex').slice(0, 4), '78da');
console.log('PASS: browser deflate round trips');
const f = new Map([['a', {index: 1, offset: 0, size: 10}], ['b', {index: 2, offset: 64, size: 10}], ['c', {index: 3, offset: 200, size: 5}]]);
assert.deepEqual([...place(f, {a: 60, b: 100})], [['a', 0], ['b', 64]]);
assert.deepEqual([...place(f, {a: 70})], [['a', 96]]);
console.log('PASS: placement keeps slots and uses first free gap');

if (process.argv.includes('--integration')) {
  const iso = await open('private/GGPE02.iso');
  const read = async (at, n) => { const b = Buffer.alloc(n); await iso.read(b, 0, n, at); return new Uint8Array(b); };
  const header = await read(0, 0x440);
  const view = new DataView(header.buffer);
  const fst = view.getUint32(0x424), size = view.getUint32(0x428);
  const table = await read(fst, size);
  const tv = new DataView(table.buffer), count = tv.getUint32(8), files = new Map();
  for (let i = 1; i < count; i++) {
    const word = tv.getUint32(i * 12); if (word >>> 24) continue;
    const at = count * 12 + (word & 0xffffff);
    files.set(String.fromCharCode(...table.subarray(at, table.indexOf(0, at))), [tv.getUint32(i * 12 + 4), tv.getUint32(i * 12 + 8)]);
  }
  for (const layout of ['arcade', 'doubledash']) {
    const pkg = JSON.parse(await readFile(`build/button-ui/crosscheck/${layout}.json`, 'utf8'));
    const out = await replacements(name => read(...files.get(name)), pkg);
    for (const [name, data] of Object.entries(out)) {
      const expected = await readFile(`build/button-ui/crosscheck/${layout}-${name}`);
      assert.ok(Buffer.from(data).equals(expected), `${layout} ${name} differs from Python`);
    }
    console.log(`PASS: browser ${layout} prompt files match Python byte for byte (${Object.keys(out).length} files)`);
  }
  await iso.close();
}
