/**
 * Examine a design policy.
 *
 *     pnpm -s exam challenges/two_wavelengths practice-1     practice, any seed
 *     pnpm -s exam challenges/two_wavelengths many-1 200     practice with more tasks: less luck
 *     pnpm -s exam challenges/two_wavelengths --final        the frozen policy, once
 *
 * The final exam draws its tasks from the hash of the commit that holds the policy, so nobody can
 * choose easy ones, and refuses to run with uncommitted changes.
 */
import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { access, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';
import { judgeExam } from '../core/src/exam.js';
import { projectRoot } from '../core/src/paths.js';
import { sitAll, sittingsFor } from './sitting.js';

const git = async (...args: string[]) =>
  (await promisify(execFile)('git', args, { cwd: projectRoot })).stdout.trim();
const [folder, seedArgument, tasksArgument] = process.argv.slice(2);
if (!folder || !seedArgument)
  throw new Error('Usage: pnpm -s exam CHALLENGE_FOLDER SEED [TASKS] | --final');
const final = seedArgument === '--final';
if (final && tasksArgument) throw new Error('The final exam has the number of tasks it states');
if (final && (await git('status', '--porcelain')))
  throw new Error('Commit everything first: the final exam is for a frozen policy');
const commit = await git('rev-parse', 'HEAD');
const seed = final ? commit : seedArgument;
const json = async (file: string) => JSON.parse(await readFile(file, 'utf8'));
const stated = await json(path.join(folder, 'challenge.json'));
if (tasksArgument) {
  if (!(Number(tasksArgument) >= stated.tasks))
    throw new Error(`Practice has at least the ${stated.tasks} tasks of the exam`);
  stated.tasks = Number(tasksArgument);
}
const forLine = stated.kind === 'line';
const policy = path.join(folder, 'policy.py');
const hashOfPolicy = async () =>
  createHash('sha256')
    .update(await readFile(policy))
    .digest('hex');
const policy_sha256 = await hashOfPolicy();
const output = path.join(
  folder,
  'attempts',
  `${final ? `final-${commit.slice(0, 7)}` : seed}.json`,
);
if (
  await access(output).then(
    () => true,
    () => false,
  )
)
  throw new Error(`${output} exists; an exam is not repeated`);

const sittings = sittingsFor(stated, policy, seed);
const outcomes = await sitAll(sittings);
if ((await hashOfPolicy()) !== policy_sha256)
  throw new Error('The policy was changed during the exam; the result is void');
const verdict = judgeExam(stated, outcomes);
const record = {
  challenge: stated.name,
  final,
  seed,
  commit,
  policy_sha256,
  ...verdict,
  results: sittings.map((s, i) => ({ ...s.request, ...outcomes[i] })),
};
await writeFile(output, JSON.stringify(record, null, 1) + '\n');
if (stated.fabrication && !forLine)
  console.log(`${verdict.zero_shot}/${verdict.tasks} passed before their heaters were set`);
console.log(`${verdict.passed}/${verdict.tasks} passed; ${verdict.met ? 'met' : 'NOT met'}`);
