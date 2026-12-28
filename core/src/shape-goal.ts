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
/** Reflected copies of the strips that lie off the axis of a device symmetric in y. */
const reflections = (strips: ResolvedStrip[]): ResolvedStrip[] =>
  strips
    .filter((s) => s.axis === 'x' && s.stations.some((p) => p.centre_um !== 0))
    .map((s) => ({
      ...s,
      stations: s.stations.map((p) => ({ ...p, centre_um: -p.centre_um })),
    }));
/** A strip and its reflection either overlap everywhere or keep the minimum feature apart. */
function reflectionProblems(goal: ShapeGoal, strips: ResolvedStrip[]): string[] {
  return strips.flatMap((strip, i) => {
    if (strip.axis !== 'x' || strip.stations.every((p) => p.centre_um === 0)) return [];
    const gaps = strip.stations.map((p) => 2 * Math.abs(p.centre_um) - p.width_um);
    const apart = gaps.every((g) => g >= goal.minimum_feature_um - 1e-9);
    const joined = gaps.every((g) => g <= 0);
    const oneSide = strip.stations.every((p) => p.centre_um > 0);
    return (apart && oneSide) || joined ? [] : [`strip ${i}: too close to its own mirror image`];
  });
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
  if (goal.input.side !== 'west') throw new Error('The input must be on the west side.');
  for (const p of goal.outputs)
    if (p.target && p.side !== 'east') throw new Error('Only east outputs can be scored so far.');
  if (goal.mirror_y) {
    if (goal.input.centre_um !== 0) throw new Error('A mirrored device needs a centred input.');
    const key = (p: ShapeGoal['input'], sign: number) =>
      [p.side, sign * p.centre_um + 0, p.width_um, p.target].join();
    const eastWest = goal.outputs.filter((p) => p.side === 'east' || p.side === 'west');
    const all = new Set(eastWest.map((p) => key(p, 1)));
    if (eastWest.some((p) => !all.has(key(p, -1))))
      throw new Error('A mirrored device needs mirrored outputs.');
  }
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
    if (!goal.mirror_y) return { candidate: values, problems, strips };
    problems.push(...reflectionProblems(goal, strips));
    return { candidate: values, problems, strips: [...strips, ...reflections(strips)] };
  });
}
export function compileShapeCandidates(goalInput: unknown, candidates: unknown): CheckedShape[] {
  const goal = compileShapeGoal(goalInput);
  if (!Array.isArray(candidates)) throw new Error('Candidates must be a list.');
  return checkShapes(goal, candidates);
}
