/**
 * Compare a revised design policy with the version it would replace, on the same tasks and chips.
 *
 *     pnpm -s compare challenges/ring_filter_made attempts/policy-2.py policy.py SEED [NEW_TASKS]
 *
 * The tasks are those of every recorded exam, all that failed and up to ten that passed, and
 * NEW_TASKS (50) new ones from SEED. Ten tasks alone leave too much to luck.
 */
import { createHash } from 'node:crypto';
import { mkdir, readdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { judgeRevision, type Outcome } from '../core/src/exam.js';
import { projectRoot } from '../core/src/paths.js';
import { sitAll, sittingsFor, type Sitting } from './sitting.js';

const [folder, before, after, seed, count = '50'] = process.argv.slice(2);
if (!folder || !before || !after || !seed)
  throw new Error('Usage: pnpm -s compare CHALLENGE_FOLDER BEFORE.py AFTER.py SEED [NEW_TASKS]');
if (!(Number(count) >= 10)) throw new Error('At least 10 new tasks');
const attempts = path.join(folder, 'attempts');
const stated = JSON.parse(await readFile(path.join(folder, 'challenge.json'), 'utf8'));
const copies = path.join(projectRoot, 'runs', 'compare');
await mkdir(copies, { recursive: true });
/** A copy, so that nobody edits a policy while it is examined. Copies lie as deep as a policy. */
async function copy(name: string) {
  const text = await readFile(path.join(folder, name));
  const sha256 = createHash('sha256').update(text).digest('hex');
  const file = path.join(copies, `${sha256.slice(0, 16)}.py`);
  await writeFile(file, text);
  return { name, file, sha256, size: text.length };
}
const versions = [await copy(before), await copy(after)];

interface Chosen {
  from: string;
  index: number;
  earlier: boolean;
  pair: Sitting[];
}
const chosen: Chosen[] = [];
const draw = (from: string, tasks: number, from_seed: string) =>
  versions.map((v) => sittingsFor({ ...stated, tasks }, v.file, from_seed));
for (const name of (await readdir(attempts)).filter((f) => f.endsWith('.json')).sort()) {
  const record = JSON.parse(await readFile(path.join(attempts, name), 'utf8'));
  if (!record.results || !record.seed) continue;
  if (record.seed === seed) throw new Error(`${name} already used the seed ${seed}`);
  const [a, b] = draw(name, record.results.length, record.seed);
  // An exam under other rules drew other tasks; its tasks cannot be repeated.
  const same = (i: number) =>
    Object.entries(a[i].request).every(
      ([key, value]) => JSON.stringify(value) === JSON.stringify(record.results[i][key]),
    );
  let passed = 0;
  record.results.forEach((result: Outcome, index: number) => {
    if (same(index) && (!result.passed || passed++ < 10))
      chosen.push({ from: name, index, earlier: true, pair: [a[index], b[index]] });
  });
}
const [a, b] = draw(seed, Number(count), seed);
a.forEach((first, index) =>
  chosen.push({ from: seed, index, earlier: false, pair: [first, b[index]] }),
);
const output = path.join(attempts, `compare-${seed}.txt`);
const outcomes = await sitAll(chosen.flatMap((c) => c.pair));
const replays = chosen.map((c, i) => ({
  earlier: c.earlier,
  before: outcomes[2 * i].passed,
  after: outcomes[2 * i + 1].passed,
}));
const verdict = judgeRevision(replays, { before: versions[0].size, after: versions[1].size });
const row = (c: Chosen, i: number) => {
  const mark = (o: Outcome) => (o.passed ? 'pass' : `FAIL (${o.reasons.join('; ')})`);
  return `${c.from} ${c.index + 1}: ${mark(outcomes[2 * i])} -> ${mark(outcomes[2 * i + 1])}`;
};
const different = chosen.map(row).filter((_, i) => replays[i].before !== replays[i].after);
const summary = [
  `before ${versions[0].name} ${versions[0].sha256}`,
  `after  ${versions[1].name} ${versions[1].sha256}`,
  `${verdict.earlier} earlier tasks and ${verdict.tasks - verdict.earlier} new ones, seed ${seed}`,
  `passed ${verdict.passed.before} -> ${verdict.passed.after}, lost ${verdict.lost}; of the new tasks ${verdict.fresh_passed.before} -> ${verdict.fresh_passed.after}`,
  verdict.kept ? 'KEEP the revision' : `REJECT the revision: ${verdict.reasons.join('; ')}`,
  '',
  'Tasks with another result:',
  ...different,
].join('\n');
await writeFile(output, summary + '\n', { flag: 'wx' });
console.log(summary);
