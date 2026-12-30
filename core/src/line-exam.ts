/** The exam of a design policy whose request is a voltage, a bandwidth and a loss. */
import { z } from 'zod';
import { draws, range, type Outcome } from './exam.js';

export const LineChallengeSchema = z.strictObject({
  kind: z.literal('line'),
  name: z.string().regex(/^[a-z0-9_]+$/),
  request: z.string().min(1),
  pdk: z.string().min(1),
  input_port: z.string().min(1),
  half_wave_voltage_v: range,
  // Voltage and bandwidth of error-free designs; a task asks for a share of what they reach.
  ideal_bandwidth_ghz: z.array(z.tuple([z.number().positive(), z.number().positive()])).min(2),
  bandwidth_share: range,
  maximum_loss_db: z.number().positive(),
  tasks: z.number().int().min(10),
  pass_rate: z.number().min(0.9).max(1),
  fabrication: z.strictObject({
    efficiency: range,
    metal_resistance: range,
    basis: z.string().min(1),
  }),
});
export interface LineTask {
  pdk: string;
  maximum_half_wave_voltage_v: number;
  minimum_bandwidth_ghz: number;
  maximum_loss_db: number;
}
export interface LineErrors {
  efficiency: number;
  metal_resistance: number;
}
export const LineChipSchema = z.strictObject({
  half_wave_voltage_v: z.number().positive(),
  bandwidth_ghz: z.number().positive().nullable(),
});

const STEPS = 10 ** 6;
export function lineTasks(input: unknown, seed: string): { task: LineTask; chip: LineErrors }[] {
  const challenge = LineChallengeSchema.parse(input);
  const numbers = draws(seed);
  const between = ([low, high]: readonly [number, number]) =>
    low + ((high - low) * numbers.next().value!(0, STEPS)) / STEPS;
  const curve = challenge.ideal_bandwidth_ghz;
  return Array.from({ length: challenge.tasks }, () => {
    const voltage = Number(between(challenge.half_wave_voltage_v).toFixed(2));
    const i = Math.min(
      Math.max(
        curve.findIndex(([v]) => v >= voltage),
        1,
      ),
      curve.length - 1,
    );
    const [[v0, b0], [v1, b1]] = [curve[i - 1], curve[i]];
    const reachable = b0 + ((b1 - b0) * (voltage - v0)) / (v1 - v0);
    return {
      task: {
        pdk: challenge.pdk,
        maximum_half_wave_voltage_v: voltage,
        minimum_bandwidth_ghz: Number((reachable * between(challenge.bandwidth_share)).toFixed(1)),
        maximum_loss_db: challenge.maximum_loss_db,
      },
      chip: {
        efficiency: between(challenge.fabrication.efficiency),
        metal_resistance: between(challenge.fabrication.metal_resistance),
      },
    };
  });
}
/** `leaving` is the share of light that reaches all outputs together at the design wavelength. */
export function judgeLine(
  task: LineTask,
  usedPdk: string,
  measured: unknown,
  leaving: number,
  problems: string[] = [],
): Outcome & { half_wave_voltage_v: number; bandwidth_ghz: number | null; loss_db: number } {
  const chip = LineChipSchema.parse(measured);
  const reasons = [...problems];
  if (usedPdk !== task.pdk) reasons.push(`made in ${usedPdk}, not ${task.pdk}`);
  if (!(chip.half_wave_voltage_v <= task.maximum_half_wave_voltage_v))
    reasons.push(`needs ${chip.half_wave_voltage_v.toFixed(2)} V`);
  // Null means faster than the sweep, which ends far above every request.
  if (chip.bandwidth_ghz !== null && !(chip.bandwidth_ghz >= task.minimum_bandwidth_ghz))
    reasons.push(`reaches ${chip.bandwidth_ghz.toFixed(1)} GHz`);
  const loss_db = -10 * Math.log10(leaving);
  if (!(loss_db >= -1e-6 && loss_db <= task.maximum_loss_db))
    reasons.push(`loses ${loss_db.toFixed(2)} dB`);
  return { passed: !reasons.length, powers: [], heater_mw: null, reasons, ...chip, loss_db };
}
