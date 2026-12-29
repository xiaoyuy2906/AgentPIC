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
const pair = (task: string, old: number, fresh: number) => [
  trial(task, 'old', old),
  trial(task, 'new', fresh),
];
test('a strategy is kept only when its gain carries over to unseen tasks', () => {
  const won = [...pair('a', 0.5, 0.3), ...pair('b', 0.4, 0.3)];
  const decide = (practice: object[], unseen?: object[]) =>
    judgeStrategies(round(practice, unseen))[0].decision;
  assert.equal(decide(won), 'needs_held_out');
  assert.equal(decide(won, pair('c', 0.5, 0.4)), 'keep');
  assert.equal(decide(won, pair('c', 0.5, 0.6)), 'reject');
  assert.equal(decide(pair('a', 0.5, 0.49)), 'reject', 'a gain below the margin is no gain');
  const lucky = [...pair('a', 0.9, 0.1), ...pair('b', 0.4, 0.41), ...pair('d', 0.4, 0.41)];
  assert.equal(decide(lucky), 'reject', 'one lucky task does not carry the mean');
});
test('an unfair competition has no verdict', () => {
  const fair = pair('a', 0.5, 0.3);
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
  const fair = pair('a', 0.5, 0.3);
  assert.throws(() => judgeStrategies({ ...round(fair), decision: 'keep' }), /decision/);
  assert.throws(() => judgeStrategies(round([fair[0], trial('a', 'new', 1.5)])), /cannot be worse/);
});
