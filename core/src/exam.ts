/**
 * An exam for a design policy: a program that turns a request into a design, with no search and no
 * neural network. The core sets random tasks, runs what the policy writes and reads the result from
 * the simulated spectrum. Targets that a policy writes into its own design count for nothing.
 */
import { createHash } from 'node:crypto';
import { z } from 'zod';

/** Standard deviations of what fabrication gets wrong. Assumptions, stated before the exam. */
const FabricationSchema = z.strictObject({
  width_nm: z.number().nonnegative(),
  thickness_nm: z.number().nonnegative(),
  core_index: z.number().nonnegative(),
  local_width_nm: z.number().nonnegative(),
  maximum_heater_rise_k: z.number().positive(),
  basis: z.string().min(1),
});
export const range = z
  .tuple([z.number().positive(), z.number().positive()])
  .refine(([low, high]) => low < high, 'a range needs low < high');
export const ChallengeSchema = z
  .strictObject({
    name: z.string().regex(/^[a-z0-9_]+$/),
    request: z.string().min(1),
    input_port: z.string().min(1),
    output_ports: z.array(z.string().min(1)).min(2),
    wavelength_nm: range,
    spacing_nm: range,
    // With it, a task is one channel this wide for the first output, and the neighbours on both
    // sides, one spacing away, for the second.
    passband_nm: z.number().positive().optional(),
    minimum_power: z.number().gt(0.5).max(1).optional(),
    // Instead of a minimum: a task is a share of the light for the first output, within the
    // tolerance at a middle wavelength and one spacing to either side of it.
    split: z.strictObject({ share: range, tolerance: z.number().positive().max(0.05) }).optional(),
    maximum_heater_mw: z.number().nonnegative(),
    tasks: z.number().int().min(10),
    pass_rate: z.number().min(0.9).max(1),
    // With it, every task is judged on a virtual chip with random errors.
    fabrication: FabricationSchema.optional(),
  })
  .refine((c) => new Set(c.output_ports).size === c.output_ports.length, 'outputs must differ')
  .refine(
    (c) => (c.output_ports.length - 1) * c.spacing_nm[1] <= c.wavelength_nm[1] - c.wavelength_nm[0],
    'the widest channels do not fit the wavelength range',
  )
  .refine(
    (c) => !c.passband_nm || (c.output_ports.length === 2 && c.passband_nm < c.spacing_nm[0]),
    'a passband needs two outputs and must be narrower than the spacing',
  )
  .refine((c) => !c.minimum_power !== !c.split, 'state either a minimum power or a split')
  .refine(
    (c) => !c.split || (c.split.share[1] < 1 && c.output_ports.length === 2 && !c.passband_nm),
    'a split is a share below 1 between two outputs, without a passband',
  );
export type Challenge = z.infer<typeof ChallengeSchema>;
export interface ExamTask {
  input_port: string;
  /** `power` is the share a split asks for; without it the channel needs the minimum power. */
  channels: { wavelength_nm: number; output_port: string; power?: number }[];
}
export interface Measured {
  /** Problems of the run itself: refused, failed or a check that did not pass. */
  problems: string[];
  spectrum: { wavelength_nm: number; input_port: string; output_port: string; power: number }[];
  heater_mw: number;
}
/** Errors of one virtual chip; `local_width_nm` is a deviation from which each guide draws its own. */
export interface ChipErrors {
  width_nm: number;
  thickness_nm: number;
  core_index: number;
  local_width_nm: number;
  seed: number;
}
export const ChipResultSchema = z.strictObject({
  as_made: z.array(z.number()),
  calibrated: z.array(z.number()),
  phases: z.record(z.string(), z.number()),
});
export interface Outcome {
  passed: boolean;
  powers: (number | null)[];
  heater_mw: number | null;
  reasons: string[];
  chip?: ChipErrors;
  /** Whether the chip passed before anyone touched its heaters, and the powers it then had. */
  zero_shot?: boolean;
  as_made?: number[];
}

/** Whole numbers from a seed: the same seed gives the same exam on every computer. */
export function* draws(seed: string): Generator<(low: number, high: number) => number> {
  for (let i = 0; ; i++) {
    const value = createHash('sha256').update(`${seed}:${i}`).digest().readUIntBE(0, 6) / 2 ** 48;
    yield (low, high) => low + Math.floor(value * (high - low + 1));
  }
}
export function examTasks(input: unknown, seed: string): ExamTask[] {
  const challenge = ChallengeSchema.parse(input);
  const numbers = draws(seed);
  const draw = (low: number, high: number) => numbers.next().value!(low, high);
  const [first, last] = challenge.wavelength_nm;
  return Array.from({ length: challenge.tasks }, () => {
    const spacing = draw(...challenge.spacing_nm);
    if (challenge.split) {
      const [low, high] = challenge.split.share;
      const power = draw(Math.round(100 * low), Math.round(100 * high)) / 100;
      const middle = draw(first, last);
      return {
        input_port: challenge.input_port,
        channels: [-spacing, 0, spacing].map((offset) => ({
          wavelength_nm: middle + offset,
          output_port: challenge.output_ports[0],
          power,
        })),
      };
    }
    if (challenge.passband_nm) {
      const [own, others] = challenge.output_ports;
      const middle = draw(first, last);
      const half = challenge.passband_nm / 2;
      const channel = (offset: number, output_port: string) => ({
        wavelength_nm: Number((middle + offset).toFixed(6)),
        output_port,
      });
      return {
        input_port: challenge.input_port,
        channels: [
          ...[0, -half, half].map((offset) => channel(offset, own)),
          ...[-spacing, spacing].map((offset) => channel(offset, others)),
        ],
      };
    }
    const width = spacing * (challenge.output_ports.length - 1);
    const lowest = draw(first, last - width);
    const wavelengths = challenge.output_ports.map((_, i) => lowest + i * spacing);
    if (draw(0, 1)) wavelengths.reverse();
    return {
      input_port: challenge.input_port,
      channels: challenge.output_ports.map((output_port, i) => ({
        wavelength_nm: wavelengths[i],
        output_port,
      })),
    };
  });
}
/** Errors never reach the policy: it has to design for chips it does not know. */
export function examChips(input: unknown, seed: string): ChipErrors[] {
  const { fabrication, tasks } = ChallengeSchema.parse(input);
  if (!fabrication) return [];
  return Array.from({ length: tasks }, (_, i) => {
    const uniform = (name: string) =>
      (createHash('sha256').update(`${seed}:chip:${i}:${name}`).digest().readUIntBE(0, 6) + 1) /
      (2 ** 48 + 1);
    const normal = (name: string) =>
      Math.sqrt(-2 * Math.log(uniform(`${name}:a`))) * Math.cos(2 * Math.PI * uniform(`${name}:b`));
    return {
      width_nm: fabrication.width_nm * normal('width'),
      thickness_nm: fabrication.thickness_nm * normal('thickness'),
      core_index: fabrication.core_index * normal('index'),
      local_width_nm: fabrication.local_width_nm,
      seed: Math.floor(uniform('local') * 2 ** 32),
    };
  });
}
/** What is wrong with the light of one channel, or null. */
function problemOf(challenge: Challenge, channel: ExamTask['channels'][number], power: number) {
  const { split, minimum_power } = challenge;
  const arrives = `${channel.wavelength_nm} nm: ${(100 * power).toFixed(1)} % arrives`;
  if (!(power >= 0 && power <= 1 + 1e-6)) return arrives;
  if (!split) return power >= minimum_power! ? null : arrives;
  if (channel.power === undefined) throw new Error('a split needs the share it asks for');
  const wanted = `${arrives}, ${(100 * channel.power).toFixed(0)} % wanted`;
  return Math.abs(power - channel.power) <= split.tolerance + 1e-9 ? null : wanted;
}
/** `heaters` are the power and temperature that the calibrated phases need, worked out by the core. */
export function judgeChip(
  input: unknown,
  task: ExamTask,
  measured: unknown,
  heaters: { power_mw: number; rise_k: number }[],
  problems: string[] = [],
): Outcome {
  const challenge = ChallengeSchema.parse(input);
  const chip = ChipResultSchema.parse(measured);
  const limits = challenge.fabrication;
  if (!limits) throw new Error('this challenge has no fabrication errors');
  if ([chip.as_made, chip.calibrated].some((p) => p.length !== task.channels.length))
    throw new Error('one power per channel is required');
  const reasons = [...problems];
  const wrong = (power: number, i: number) => problemOf(challenge, task.channels[i], power);
  reasons.push(...chip.calibrated.map(wrong).filter((reason) => reason !== null));
  const heater_mw = heaters.reduce((sum, h) => sum + h.power_mw, 0);
  if (!(heater_mw <= challenge.maximum_heater_mw * (1 + 1e-9)))
    reasons.push(`heaters take ${heater_mw.toFixed(1)} mW`);
  const hottest = Math.max(0, ...heaters.map((h) => h.rise_k));
  if (!(hottest <= limits.maximum_heater_rise_k * (1 + 1e-9)))
    reasons.push(`a heater is ${hottest.toFixed(0)} K hotter than the chip`);
  const zero_shot = !problems.length && !chip.as_made.some((power, i) => wrong(power, i));
  const { calibrated: powers, as_made } = chip;
  return { passed: !reasons.length, powers, heater_mw, reasons, zero_shot, as_made };
}
export function judgeTask(input: unknown, task: ExamTask, measured: Measured): Outcome {
  const challenge = ChallengeSchema.parse(input);
  const reasons = [...measured.problems];
  const powers = task.channels.map((channel) => {
    const row = measured.spectrum.find(
      (r) =>
        r.input_port === task.input_port &&
        r.output_port === channel.output_port &&
        Math.abs(r.wavelength_nm - channel.wavelength_nm) < 1e-6,
    );
    if (!row) reasons.push(`${channel.wavelength_nm} nm was not simulated`);
    const wrong = row && problemOf(challenge, channel, row.power);
    if (wrong) reasons.push(wrong);
    return row ? row.power : null;
  });
  if (!(measured.heater_mw <= challenge.maximum_heater_mw))
    reasons.push(`heaters take ${measured.heater_mw.toFixed(1)} mW`);
  return { passed: !reasons.length, powers, heater_mw: measured.heater_mw, reasons };
}
/** Every task counts, also those that crashed. */
export function judgeExam(
  challenge: { tasks: number; pass_rate: number; fabrication?: unknown },
  outcomes: Outcome[],
) {
  if (!(challenge.pass_rate >= 0.9)) throw new Error('the pass rate is at least 90 %');
  if (outcomes.length !== challenge.tasks) throw new Error('every task needs an outcome');
  const passed = outcomes.filter((o) => o.passed).length;
  const zero_shot = challenge.fabrication ? outcomes.filter((o) => o.zero_shot).length : undefined;
  return {
    passed,
    zero_shot,
    tasks: outcomes.length,
    met: passed / outcomes.length >= challenge.pass_rate,
  };
}
/** One task sat by the version in use and by its revision. */
export interface Replay {
  /** From an earlier exam, or new to both. */
  earlier: boolean;
  before: boolean;
  after: boolean;
}
/**
 * Whether a revision replaces the version in use: it must not pass fewer of the earlier tasks, nor
 * fewer of the new ones, which it was not written for; and it must pass more in all, or as many
 * with shorter code.
 */
export function judgeRevision(replays: Replay[], size: { before: number; after: number }) {
  const earlier = replays.filter((r) => r.earlier);
  if (!earlier.length || replays.length - earlier.length < 10)
    throw new Error('a comparison needs earlier tasks and at least 10 new ones');
  const count = (rows: Replay[], key: 'before' | 'after') => rows.filter((r) => r[key]).length;
  const passed = { before: count(replays, 'before'), after: count(replays, 'after') };
  const reasons: string[] = [];
  if (count(earlier, 'after') < count(earlier, 'before'))
    reasons.push('it passes fewer of the earlier tasks');
  const fresh = replays.filter((r) => !r.earlier);
  if (count(fresh, 'after') < count(fresh, 'before'))
    reasons.push('it passes fewer of the new tasks');
  if (passed.after === passed.before && !(size.after < size.before))
    reasons.push('it passes no more tasks and is not shorter');
  const fresh_passed = { before: count(fresh, 'before'), after: count(fresh, 'after') };
  const lost = replays.filter((r) => r.before && !r.after).length;
  return {
    passed,
    fresh_passed,
    tasks: replays.length,
    earlier: earlier.length,
    lost,
    kept: !reasons.length,
    reasons,
  };
}
