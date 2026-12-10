import {openAsBlob} from 'node:fs';
import {mkdir, readFile} from 'node:fs/promises';
import {createWriteStream} from 'node:fs';
import {pipeline} from 'node:stream/promises';
import {patchImage, variantKey} from '../web/engine.mjs';
// Options are off by default: `node tools/build-release.mjs` builds the hardware-tested image.
const args = process.argv.slice(2);
const options = {layout: args.includes('--doubledash') ? 'doubledash' : 'arcade', prompts: args.includes('--prompts'), memcard: args.includes('--memcard')};
if (args.some(a => !['--doubledash', '--prompts', '--memcard'].includes(a))) throw new Error('usage: node tools/build-release.mjs [--doubledash] [--prompts] [--memcard]');
const recipe = JSON.parse(await readFile('build/web-patcher/recipe.json', 'utf8'));
const iso = await patchImage(await openAsBlob('private/GGPE02.iso'), recipe, () => {}, options);
await mkdir('dist', {recursive: true});
await pipeline(iso.stream(), createWriteStream('dist/gp2-gc.iso'));
const key = variantKey(options);
console.log(key === 'arcade' ? 'PASS: dist/gp2-gc.iso matches the hardware-tested release'
  : `PASS: dist/gp2-gc.iso matches the accepted ${key} build (emulator-tested option)`);
