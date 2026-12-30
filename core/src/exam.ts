/**
 * An exam for a design policy: a program that turns a request into a design, with no search and no
 * neural network. The core sets random tasks, runs what the policy writes and reads the result from
 * the simulated spectrum. Targets that a policy writes into its own design count for nothing.
 */
import { createHash } from 'node:crypto';
import { z } from 'zod';

const range = z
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
    minimum_power: z.number().gt(0.5).max(1),
    maximum_heater_mw: z.number().nonnegative(),
    tasks: z.number().int().min(10),
    pass_rate: z.number().min(0.9).max(1),
  })
  .refine((c) => new Set(c.output_ports).size === c.output_ports.length, 'outputs must differ')
  .refine(
    (c) => (c.output_ports.length - 1) * c.spacing_nm[1] <= c.wavelength_nm[1] - c.wavelength_nm[0],
    'the widest channels do not fit the wavelength range',
  );
export type Challenge = z.infer<typeof ChallengeSchema>;
export interface ExamTask {
  input_port: string;
  channels: { wavelength_nm: number; output_port: string }[];
}
export interface Measured {
  /** Problems of the run itself: refused, failed or a check that did not pass. */
  problems: string[];
  spectrum: { wavelength_nm: number; input_port: string; output_port: string; power: number }[];
  heater_mw: number;
}
export interface Outcome {
  passed: boolean;
  powers: (number | null)[];
  heater_mw: number | null;
  reasons: string[];
}

/** Whole numbers from a seed: the same seed gives the same exam on every computer. */
function* draws(seed: string): Generator<(low: number, high: number) => number> {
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
    else if (!(row.power >= challenge.minimum_power && row.power <= 1 + 1e-6))
      reasons.push(`${channel.wavelength_nm} nm: ${(100 * row.power).toFixed(1)} % arrives`);
    return row ? row.power : null;
  });
  if (!(measured.heater_mw <= challenge.maximum_heater_mw))
    reasons.push(`heaters take ${measured.heater_mw.toFixed(1)} mW`);
  return { passed: !reasons.length, powers, heater_mw: measured.heater_mw, reasons };
}
/** Every task counts, also those that crashed. */
export function judgeExam(input: unknown, outcomes: Outcome[]) {
  const challenge = ChallengeSchema.parse(input);
  if (outcomes.length !== challenge.tasks) throw new Error('every task needs an outcome');
  const passed = outcomes.filter((o) => o.passed).length;
  return { passed, tasks: outcomes.length, met: passed / outcomes.length >= challenge.pass_rate };
}
