/** The gate of the 3D shape search: a shape is resolved and checked here before any simulation. */
import {
  ShapeCandidateSchema,
  ShapeGoalSchema,
  type ShapeCandidate,
  type ShapeGoal,
} from './contracts.js';
import type { CheckedCandidate } from './line-goal.js';

export interface ResolvedStrip {
  axis: 'x' | 'y';
  mirrored: boolean;
  stations: { at_um: number; centre_um: number; width_um: number }[];
}
export interface CheckedShape extends CheckedCandidate {
  strips: ResolvedStrip[];
}
const resolve = (goal: ShapeGoal, values: ShapeCandidate): ResolvedStrip[] => {
  const length = (v: number | string) => (typeof v === 'number' ? v : values[v]);
  return goal.strips.map((s) => ({
    axis: s.axis,
    mirrored: s.mirrored,
    stations: s.stations.map((p) => ({
      at_um: length(p.at_um),
      centre_um: length(p.centre_um),
      width_um: length(p.width_um),
    })),
  }));
};
function shapeProblems(goal: ShapeGoal, strips: ResolvedStrip[]): string[] {
  const problems: string[] = [];
  const tolerance = 1e-9;
  strips.forEach((strip, i) => {
    const [along, across] = strip.axis === 'x' ? goal.region_um : [...goal.region_um].reverse();
    if (strip.mirrored && strip.stations[0].at_um !== 0)
      problems.push(`strip ${i}: a mirrored strip must start at 0`);
    strip.stations.forEach((p, j) => {
      const where = `strip ${i} station ${j}`;
      if (j && p.at_um <= strip.stations[j - 1].at_um)
        problems.push(`${where}: stations must advance along the strip`);
      if (p.width_um < goal.minimum_feature_um - tolerance)
        problems.push(`${where}: narrower than the minimum feature`);
      if (
        Math.abs(p.at_um) > along / 2 + tolerance ||
        Math.abs(p.centre_um) + p.width_um / 2 > across / 2 + tolerance
      )
        problems.push(`${where}: outside the region`);
    });
  });
  return problems;
}
export function compileShapeGoal(input: unknown): ShapeGoal {
  const goal = ShapeGoalSchema.parse(input);
  const known = new Set(Object.keys(goal.parameters));
  const used = goal.strips.flatMap((s) => s.stations.flatMap((p) => Object.values(p)));
  for (const v of used)
    if (typeof v === 'string' && !known.has(v)) throw new Error(`Unknown shape parameter ${v}.`);
  for (const key of known)
    if (!used.includes(key)) throw new Error(`Shape parameter ${key} is not used.`);
  if (goal.stack.core_index <= goal.stack.cladding_index)
    throw new Error('The core index must exceed the cladding index.');
  // The reference field is that of the input guide, so a scored output must look like it.
  const { side, centre_um, width_um } = goal.input;
  if (side !== 'west') throw new Error('The input must be on the west side.');
  for (const p of goal.outputs)
    if (p.target && (p.side !== 'east' || p.centre_um !== centre_um || p.width_um !== width_um))
      throw new Error('Only an east output in line with the input can be scored so far.');
  const share = goal.outputs.reduce((sum, p) => sum + (p.target ?? 0), 0);
  if (Math.abs(share - 1) > 1e-6) throw new Error('Output targets must add up to 1.');
  const [start] = checkShapes(goal, [goal.start]);
  if (start.problems.length) throw new Error(`Start: ${start.problems.join('; ')}`);
  return goal;
}
function checkShapes(goal: ShapeGoal, candidates: unknown[]): CheckedShape[] {
  const names = Object.keys(goal.parameters);
  return candidates.map((candidate) => {
    const parsed = ShapeCandidateSchema.safeParse(candidate);
    const reject = (problems: string[]) => ({ candidate, problems, strips: [] });
    if (!parsed.success)
      return reject(parsed.error.issues.map((i) => `${i.path.join('.')}: ${i.message}`));
    const values = parsed.data;
    const problems = [
      ...names.filter((k) => !(k in values)).map((k) => `${k} is missing`),
      ...Object.keys(values)
        .filter((k) => !names.includes(k))
        .map((k) => `${k} is not a parameter of the goal`),
    ];
    if (problems.length) return reject(problems);
    for (const k of names)
      if (values[k] < goal.parameters[k][0] || values[k] > goal.parameters[k][1])
        problems.push(`${k} is outside the goal's range`);
    const strips = resolve(goal, values);
    problems.push(...shapeProblems(goal, strips));
    return { candidate: values, problems, strips };
  });
}
export function compileShapeCandidates(goalInput: unknown, candidates: unknown): CheckedShape[] {
  const goal = compileShapeGoal(goalInput);
  if (!Array.isArray(candidates)) throw new Error('Candidates must be a list.');
  return checkShapes(goal, candidates);
}
