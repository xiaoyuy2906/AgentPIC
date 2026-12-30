import assert from 'node:assert/strict';
import { test } from 'node:test';
import { judgeStrategies } from '../src/strategy-verdict.js';

const trial = (task: string, strategy: string, best: number, change = {}) => ({
  task,
  strategy,
  seed: 0,
  evaluator: '0123456789abcdef',
  start_db: 1,
  best_db: best,
  simulations: 30,
  rejected: 0,
  ...change,
});
const round = (practice: object[], held_out: object[] = []) => ({
  baseline: 'old',
  strategies_sha256: 'a'.repeat(64),
  layers: 4,
  max_simulations: 30,
  practice,
  held_out,
});
/** Two strategies from the same starts; every start has its own loss. */
const pair = (task: string, old: number[], fresh: number[]) =>
  old.flatMap((best, seed) => {
    const change = { seed, start_db: 1 + seed / 100 };
    return [trial(task, 'old', best, change), trial(task, 'new', fresh[seed], change)];
  });
const judged = (practice: object[], unseen?: object[]) =>
  judgeStrategies(round(practice, unseen))[0];
test('a strategy is kept only when its gain carries over to unseen tasks', () => {
  const won = [
    ...pair('a', [0.5, 0.52, 0.49], [0.3, 0.31, 0.3]),
    ...pair('b', [0.4, 0.41, 0.42], [0.3, 0.3, 0.33]),
  ];
  const old = [0.5, 0.51, 0.49];
  assert.equal(judged(won).decision, 'needs_held_out');
  assert.equal(judged(won, pair('c', old, [0.4, 0.42, 0.4])).decision, 'keep');
  assert.equal(judged(won, pair('c', old, [0.6, 0.6, 0.61])).decision, 'reject');
  assert.equal(judged(won, pair('c', old, [0.3, 0.55, 0.4])).decision, 'undecided');
  const slight = judged(pair('a', old, [0.49, 0.501, 0.481]));
  assert.equal(slight.decision, 'reject', 'a gain below the margin is no gain');
});
test('a gain within the scatter between starts decides nothing', () => {
  const noisy = judged(pair('a', [0.1, 0.31, 0.13, 0.1], [0.12, 0.1, 0.11, 0.12]));
  assert.ok(noisy.practice.mean_gain_db > 0.02 && noisy.practice.standard_error_db! > 0.02);
  assert.equal(noisy.decision, 'undecided');
  const lucky = [
    ...pair('a', [0.9, 0.9, 0.9], [0.1, 0.1, 0.1]),
    ...pair('b', [0.4, 0.4, 0.4], [0.41, 0.41, 0.41]),
    ...pair('d', [0.4, 0.4, 0.4], [0.41, 0.41, 0.41]),
  ];
  assert.equal(judged(lucky).decision, 'undecided', 'one lucky task does not carry the mean');
});
test('repeating one start is not evidence', () => {
  const same = pair('a', [0.5, 0.5, 0.5], [0.3, 0.3, 0.3]).map((t) => ({ ...t, start_db: 1 }));
  assert.equal(judged(same).decision, 'undecided');
  assert.match(judged(same).reason, /different starts/);
});
test('an unfair competition has no verdict', () => {
  const fair = pair('a', [0.5], [0.3]);
  const cases: [object[], object[], RegExp][] = [
    [[fair[0], trial('a', 'new', 0.3, { simulations: 31 })], [], /exceeded the budget/],
    [[fair[0], trial('a', 'new', 0.3, { evaluator: 'f'.repeat(16) })], [], /scored differently/],
    [[fair[0], trial('a', 'new', 0.3, { start_db: 2 })], [], /scored differently/],
    [[...fair, trial('b', 'old', 0.5)], [], /did not meet/],
    [[...fair, fair[1]], [], /repeated/],
    [[fair[1]], [], /did not take part/],
    [fair, fair, /both a practice and a held-out/],
  ];
  for (const [practice, unseen, message] of cases)
    assert.throws(() => judgeStrategies(round(practice, unseen)), message);
});
test('a round cannot carry its own verdict or impossible scores', () => {
  const fair = pair('a', [0.5], [0.3]);
  assert.throws(() => judgeStrategies({ ...round(fair), decision: 'keep' }), /decision/);
  assert.throws(() => judgeStrategies(round([fair[0], trial('a', 'new', 1.5)])), /cannot be worse/);
});
