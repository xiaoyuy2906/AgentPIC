/** Check a finished shape search. Python computes; nothing it reports is believed unchecked. */
import { ShapeResultSchema, type ShapeCandidate, type ShapeResult } from './contracts.js';
import { compileShapeCandidates, compileShapeGoal } from './shape-goal.js';

export interface CheckedResult {
  meets_goal: boolean;
  improved: boolean;
  simulations: number;
  rejected: number;
}
/** Light cannot be created; a little more than all of it is the solver's stated error. */
const POWER_TOLERANCE = 0.005;

function scoreProblems(result: ShapeResult, targets: number[], wavelengths: number): string[] {
  const problems: string[] = [];
  for (const which of ['start', 'winner'] as const) {
    const { loss_db: loss, transmission } = result[which];
    if (
      transmission.length !== targets.length ||
      transmission.some((t) => t.length !== wavelengths)
    )
      problems.push(`${which}: one power per scored output and wavelength is required`);
    else {
      const perWavelength = (f: (share: number, output: number) => number) =>
        transmission[0].map((_, i) => transmission.reduce((sum, t, o) => sum + f(t[i], o), 0));
      const total = Math.max(...perWavelength((share) => share));
      if (transmission.flat().some((t) => t < 0) || total > 1 + POWER_TOLERANCE)
        problems.push(`${which}: more light leaves than enters`);
      // The loss must be the one these powers and the goal's targets give.
      const split = perWavelength((share, o) => Math.sqrt(targets[o] * Math.max(0, share)));
      const mean = split.reduce((sum, a) => sum + a * a, 0) / split.length;
      if (Math.abs(-10 * Math.log10(mean) - loss) > 0.001)
        problems.push(`${which}: the loss does not follow from the powers`);
    }
  }
  return problems;
}
export function checkShapeResult(goalInput: unknown, input: unknown): CheckedResult {
  const goal = compileShapeGoal(goalInput);
  const result = ShapeResultSchema.parse(input);
  const names = Object.keys(goal.parameters);
  const parametersOf = (row: Record<string, unknown>) =>
    Object.fromEntries(names.map((k) => [k, row[k]])) as ShapeCandidate;
  const same = (a: ShapeCandidate, b: ShapeCandidate) => names.every((k) => a[k] === b[k]);
  const problems: string[] = [];
  if (result.goal !== goal.name) problems.push('the result belongs to another goal');
  const scored = result.journal.filter((r) => typeof r.loss_db === 'number');
  const rejected = result.journal.filter((r) => Array.isArray(r.rejected) && r.rejected.length);
  if (scored.length + rejected.length !== result.journal.length)
    problems.push('every journal row needs a loss or the reasons for its rejection');
  if (scored.length > goal.max_evaluations)
    problems.push(`${scored.length} simulations exceed the budget of ${goal.max_evaluations}`);
  // Judged again here, whatever the search says it checked.
  compileShapeCandidates(goal, [...scored.map(parametersOf), result.parameters]).forEach((c, i) => {
    if (c.problems.length) problems.push(`simulated shape ${i}: ${c.problems.join(', ')}`);
  });
  if (!scored.length || !same(parametersOf(result.journal[0]), goal.start))
    problems.push('the search did not begin at the start');
  const best = Math.min(...scored.map((r) => r.loss_db as number));
  if (!scored.some((r) => r.loss_db === best && same(parametersOf(r), result.parameters)))
    problems.push('the winner is not the best shape in the journal');
  const targets = goal.outputs.flatMap((o) => (o.target ? [o.target] : []));
  problems.push(...scoreProblems(result, targets, goal.wavelengths_um.length));
  if (problems.length) throw new Error(`Search result refused: ${problems.join('; ')}`);
  return {
    meets_goal: result.winner.loss_db <= goal.maximum_loss_db,
    improved: result.winner.loss_db < result.start.loss_db,
    simulations: scored.length,
    rejected: rejected.length,
  };
}
