/**
 * The judge of a changed search strategy: it is kept only if it wins from several starts by more than
 * luck explains, and does so again on unseen tasks.
 */
import { StrategyRoundSchema, type StrategyRound, type StrategyTrial } from './contracts.js';

/** Runs from fewer different starts than this cannot show how much of a score is luck. */
const MINIMUM_STARTS = 3;
/** A difference counts when it exceeds this many standard errors. */
const STANDARD_ERRORS = 2.5;

export interface Comparison {
  mean_gain_db: number;
  // Of the mean gain, from the scatter between starts of the same task; null with too few starts.
  standard_error_db: number | null;
  wins: number;
  losses: number;
  outcome: 'better' | 'not_better' | 'undecided';
}
export interface Verdict {
  strategy: string;
  decision: 'keep' | 'reject' | 'undecided' | 'needs_held_out';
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
const average = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;
function compare(round: StrategyRound, trials: StrategyTrial[], strategy: string): Comparison {
  const baseline = new Map(
    trials.filter((t) => t.strategy === round.baseline).map((t) => [cell(t), t.best_db]),
  );
  const own = trials.filter((t) => t.strategy === strategy);
  const gain = (t: StrategyTrial) => baseline.get(cell(t))! - t.best_db;
  const tasks = unique(own.map((t) => t.task)).map((task) => own.filter((t) => t.task === task));
  const mean = average(tasks.map((runs) => average(runs.map(gain))));
  const wins = own.filter((t) => gain(t) > 0).length;
  const losses = own.filter((t) => gain(t) < 0).length;
  // Repeating a run from the same start repeats its luck, so only different starts count.
  const starts = Math.min(...tasks.map((runs) => unique(runs.map((t) => t.start_db)).length));
  if (starts < MINIMUM_STARTS)
    return { mean_gain_db: mean, standard_error_db: null, wins, losses, outcome: 'undecided' };
  const variances = tasks.map((runs) => {
    const centre = average(runs.map(gain));
    const spread = runs.reduce((sum, t) => sum + (gain(t) - centre) ** 2, 0) / (runs.length - 1);
    return spread / runs.length;
  });
  const error = Math.sqrt(variances.reduce((a, b) => a + b, 0)) / tasks.length;
  const outcome =
    // One lucky task must not carry the mean.
    mean >= round.margin_db && mean >= STANDARD_ERRORS * error && wins > losses
      ? 'better'
      : mean + STANDARD_ERRORS * error < round.margin_db
        ? 'not_better'
        : 'undecided';
  return { mean_gain_db: mean, standard_error_db: error, wins, losses, outcome };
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
      const unclear = (c: Comparison, where: string) =>
        c.standard_error_db === null
          ? `fewer than ${MINIMUM_STARTS} different starts on the ${where} tasks`
          : `the difference on the ${where} tasks is within the luck of the start`;
      const [decision, reason]: [Verdict['decision'], string] =
        onPractice.outcome === 'not_better'
          ? ['reject', 'not better than the baseline on the practice tasks']
          : onPractice.outcome === 'undecided'
            ? ['undecided', unclear(onPractice, 'practice')]
            : !onHeldOut
              ? ['needs_held_out', 'won on the practice tasks only']
              : onHeldOut.outcome === 'better'
                ? ['keep', 'better on practice and on unseen tasks']
                : onHeldOut.outcome === 'not_better'
                  ? ['reject', 'the gain did not carry over to unseen tasks']
                  : ['undecided', unclear(onHeldOut, 'held-out')];
      return { strategy, decision, practice: onPractice, held_out: onHeldOut, reason };
    });
}
