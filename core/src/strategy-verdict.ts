/** The judge of a changed search strategy: it is kept only if it also wins on unseen tasks. */
import { StrategyRoundSchema, type StrategyRound, type StrategyTrial } from './contracts.js';

export interface Comparison {
  mean_gain_db: number;
  wins: number;
  losses: number;
  better: boolean;
}
export interface Verdict {
  strategy: string;
  decision: 'keep' | 'reject' | 'needs_held_out';
  practice: Comparison;
  held_out: Comparison | null;
  reason: string;
}
const unique = <T>(values: T[]) => [...new Set(values)];
const cell = (t: StrategyTrial) => `${t.task}#${t.seed}`;

/** Every strategy must have met the same tasks, seeds, scorer and start within the budget. */
function fairnessProblems(round: StrategyRound, trials: StrategyTrial[], set: string): string[] {
  const problems: string[] = [];
  const byStrategy = new Map(
    unique(trials.map((t) => t.strategy)).map((s) => [s, trials.filter((t) => t.strategy === s)]),
  );
  const reference = new Map((byStrategy.get(round.baseline) ?? []).map((t) => [cell(t), t]));
  if (!reference.size) return [`${set}: the baseline ${round.baseline} did not take part`];
  for (const [strategy, own] of byStrategy) {
    const met = new Set(own.map(cell));
    if (met.size !== own.length) problems.push(`${set}: ${strategy} repeated a task and seed`);
    if (met.size !== reference.size || [...met].some((c) => !reference.has(c)))
      problems.push(`${set}: ${strategy} did not meet the baseline's tasks and seeds`);
    for (const t of own) {
      const other = reference.get(cell(t));
      if (t.simulations > round.max_simulations)
        problems.push(`${set}: ${strategy} exceeded the budget on ${cell(t)}`);
      if (other && (t.evaluator !== other.evaluator || t.start_db !== other.start_db))
        problems.push(`${set}: ${strategy} was scored differently on ${cell(t)}`);
    }
  }
  return problems;
}
function compare(round: StrategyRound, trials: StrategyTrial[], strategy: string): Comparison {
  const baseline = new Map(
    trials.filter((t) => t.strategy === round.baseline).map((t) => [cell(t), t.best_db]),
  );
  const gains = trials
    .filter((t) => t.strategy === strategy)
    .map((t) => baseline.get(cell(t))! - t.best_db);
  const mean = gains.reduce((a, b) => a + b, 0) / gains.length;
  const wins = gains.filter((g) => g > 0).length;
  const losses = gains.filter((g) => g < 0).length;
  // One lucky task must not carry the mean.
  return { mean_gain_db: mean, wins, losses, better: mean >= round.margin_db && wins > losses };
}
export function judgeStrategies(input: unknown): Verdict[] {
  const round = StrategyRoundSchema.parse(input);
  const { practice, held_out: heldOut } = round;
  const problems = fairnessProblems(round, practice, 'practice');
  if (heldOut.length) problems.push(...fairnessProblems(round, heldOut, 'held-out'));
  const practised = new Set(practice.map((t) => t.task));
  for (const task of unique(heldOut.map((t) => t.task)))
    if (practised.has(task)) problems.push(`${task} is both a practice and a held-out task`);
  if (problems.length) throw new Error(`Unfair competition: ${problems.join('; ')}`);
  return unique(practice.map((t) => t.strategy))
    .filter((s) => s !== round.baseline)
    .map((strategy) => {
      const onPractice = compare(round, practice, strategy);
      const seen = heldOut.some((t) => t.strategy === strategy);
      const onHeldOut = seen ? compare(round, heldOut, strategy) : null;
      const [decision, reason] = !onPractice.better
        ? (['reject', 'not better than the baseline on the practice tasks'] as const)
        : !onHeldOut
          ? (['needs_held_out', 'won on the practice tasks only'] as const)
          : onHeldOut.better
            ? (['keep', 'better on practice and on unseen tasks'] as const)
            : (['reject', 'the gain did not carry over to unseen tasks'] as const);
      return { strategy, decision, practice: onPractice, held_out: onHeldOut, reason };
    });
}
