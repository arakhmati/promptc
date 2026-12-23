import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {advance} from './battle.js';

export function main() {
    const [steps, count, ...words] = readFileSync(0, 'utf8').trim().split(/\s+/).map(Number);
    const split = 3 * count;
    const frame = advance(words.slice(split), words.slice(0, split), steps);
    console.log(JSON.stringify(frame));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main();
