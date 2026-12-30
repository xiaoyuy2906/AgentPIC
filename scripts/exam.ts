/**
 * Examine a design policy.
 *
 *     pnpm -s exam challenges/two_wavelengths practice-1     practice, any seed
 *     pnpm -s exam challenges/two_wavelengths --final        the frozen policy, once
 *
 * The final exam draws its tasks from the hash of the commit that holds the policy, so nobody can
 * choose easy ones, and refuses to run with uncommitted changes.
 */
import { execFile, spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { access, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';
import {
  ChallengeSchema,
  examChips,
  examTasks,
  judgeChip,
  judgeExam,
  judgeTask,
  type ChipErrors,
  type ExamTask,
  type Outcome,
} from '../core/src/exam.js';
import { pythonRequest } from '../core/src/backends.js';
import { EngineeringIRSchema } from '../core/src/contracts.js';
import { heaterPoint } from '../core/src/pdk.js';
import { projectRoot } from '../core/src/paths.js';
import { Runtime } from '../core/src/runtime.js';

const WORKERS = 5;
const git = async (...args: string[]) =>
  (await promisify(execFile)('git', args, { cwd: projectRoot })).stdout.trim();
const [folder, seedArgument] = process.argv.slice(2);
if (!folder || !seedArgument) throw new Error('Usage: pnpm -s exam CHALLENGE_FOLDER SEED|--final');
const final = seedArgument === '--final';
if (final && (await git('status', '--porcelain')))
  throw new Error('Commit everything first: the final exam is for a frozen policy');
const commit = await git('rev-parse', 'HEAD');
const seed = final ? commit : seedArgument;
const json = async (file: string) => JSON.parse(await readFile(file, 'utf8'));
const challenge = ChallengeSchema.parse(await json(path.join(folder, 'challenge.json')));
const policy = path.join(folder, 'policy.py');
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
const runtime = new Runtime();

function design(task: ExamTask): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const child = spawn('uv', ['run', '--locked', 'python', policy], { cwd: projectRoot });
    let out = '',
      err = '';
    child.stdout.on('data', (d) => (out += d));
    child.stderr.on('data', (d) => (err += d));
    child.on('error', reject);
    child.on('close', (code) => {
      try {
        if (code) throw new Error(err.trim().split('\n').at(-1));
        resolve(JSON.parse(out));
      } catch (error) {
        reject(error);
      }
    });
    child.stdin.end(JSON.stringify(task));
  });
}
/** The finished design as a chip with errors: once as made, once with its heaters set. */
async function make(task: ExamTask, directory: string, chip: ChipErrors, problems: string[]) {
  const ir = EngineeringIRSchema.parse(await json(path.join(directory, 'engineering_ir.json')));
  const measured: any = await pythonRequest({
    operation: 'virtual_chip',
    ir,
    chip,
    ...task,
    limits: {
      maximum_heater_mw: challenge.maximum_heater_mw,
      maximum_heater_rise_k: challenge.fabrication!.maximum_heater_rise_k,
    },
  });
  const heaters = Object.entries<number>(measured.phases).map(([name, phase]) => {
    const heater = ir.netlist.instances.find((i) => i.name === name);
    const point =
      heater?.phase_control &&
      heaterPoint(ir.technology, heater.kind, phase, heater.phase_control.active_length_um);
    if (!point) throw new Error(`${name} is not a heater with a known power`);
    return point;
  });
  return { ...judgeChip(challenge, task, measured, heaters, problems), chip };
}
async function sit(task: ExamTask, chip?: ChipErrors): Promise<Outcome> {
  try {
    const result = await runtime.run(await design(task));
    const problems = result.status === 'completed' ? [] : [result.error ?? 'the run failed'];
    if (result.verification_status === 'failed') problems.push('a check failed');
    if (chip) return await make(task, result.artifact_directory, chip, problems);
    const at = (file: string) => path.join(result.artifact_directory, file);
    const [, ...rows] = (await readFile(at('spectrum.csv'), 'utf8')).trim().split('\n');
    const spectrum = rows.map((row) => {
      const [wavelength, output_port, input_port, , , power] = row.split(',');
      return { wavelength_nm: Number(wavelength), output_port, input_port, power: Number(power) };
    });
    const controls = Object.values(await json(at('controls.json')).catch(() => ({})));
    const heater_mw = controls.reduce<number>((sum, c: any) => sum + (c.heater_power_mw ?? NaN), 0);
    return judgeTask(challenge, task, { problems, spectrum, heater_mw });
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    return { passed: false, powers: [], heater_mw: null, reasons: [reason.slice(0, 300)] };
  }
}
const tasks = examTasks(challenge, seed);
const chips = examChips(challenge, seed);
const outcomes: Outcome[] = new Array(tasks.length);
let next = 0;
await Promise.all(
  Array.from({ length: WORKERS }, async () => {
    for (let i = next++; i < tasks.length; i = next++) {
      outcomes[i] = await sit(tasks[i], chips[i]);
      const channels = tasks[i].channels.map((c) => c.wavelength_nm).join(' / ');
      const shown = outcomes[i].powers.map((p) => p?.toFixed(4)).join(' / ');
      const made = outcomes[i].as_made?.map((p) => p.toFixed(3)).join(' / ');
      console.log(
        `${outcomes[i].passed ? 'pass' : 'FAIL'}  ${channels} nm  ${made ? `as made ${made}, set ` : ''}${shown}  ${outcomes[i].heater_mw?.toFixed(1)} mW  ${outcomes[i].reasons.join('; ')}`,
      );
    }
  }),
);
const verdict = judgeExam(challenge, outcomes);
const record = {
  challenge: challenge.name,
  final,
  seed,
  commit,
  policy_sha256: createHash('sha256')
    .update(await readFile(policy))
    .digest('hex'),
  ...verdict,
  results: tasks.map((task, i) => ({
    wavelength_nm: task.channels.map((c) => c.wavelength_nm),
    ...outcomes[i],
  })),
};
await writeFile(output, JSON.stringify(record, null, 1) + '\n');
if (chips.length)
  console.log(`${verdict.zero_shot}/${verdict.tasks} passed before their heaters were set`);
console.log(`${verdict.passed}/${verdict.tasks} passed; ${verdict.met ? 'met' : 'NOT met'}`);
