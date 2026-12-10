// Print the output size and SHA-256 of every option set, for review before they are accepted
// into tools/build-web-patcher.py OUTPUTS. Reads private/GGPE02.iso and build/web-patcher/recipe.json.
import {openAsBlob} from 'node:fs';
import {readFile} from 'node:fs/promises';
import {buildImage, variantKey} from '../web/engine.mjs';
import {hashBlob} from '../web/sha256.mjs';
const recipe = JSON.parse(await readFile('build/web-patcher/recipe.json', 'utf8'));
const input = await openAsBlob('private/GGPE02.iso');
const outputs = {};
for (const layout of ['arcade', 'doubledash']) for (const prompts of [false, true]) for (const memcard of [false, true]) {
  const key = variantKey({layout, prompts, memcard});
  const image = await buildImage(input, recipe, () => {}, {layout, prompts, memcard});
  outputs[key] = {bytes: image.size, sha256: await hashBlob(image)};
  console.log(key, image.size, outputs[key].sha256);
}
console.log(JSON.stringify(outputs));
