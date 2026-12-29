import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { test } from 'node:test';
import { projectRoot } from '../src/paths.js';
import { checkShapeResult } from '../src/shape-result.js';

const read = async (file: string) =>
  JSON.parse(await readFile(path.join(projectRoot, file), 'utf8'));
const goal = await read('goals/soi_crossing.json');
const stored = await read('docs/data/soi_crossing.search.json');
delete stored.meets_goal;
delete stored.improved;

test('the stored search is accepted, and the core says that it missed its goal', () => {
  const checked = checkShapeResult(goal, stored);
  assert.deepEqual([checked.meets_goal, checked.improved, checked.simulations], [false, true, 50]);
});
test('a search result that does not add up is refused', () => {
  const change = (edit: (r: any) => void) => {
    const copy = structuredClone(stored);
    edit(copy);
    return () => checkShapeResult(goal, copy);
  };
  const worst = stored.journal.reduce((a: any, b: any) => (b.loss_db > a.loss_db ? b : a));
  const cases: [(r: any) => void, RegExp][] = [
    [(r) => (r.meets_goal = true), /meets_goal/],
    [(r) => (r.winner.loss_db = 0.05), /does not follow from the powers/],
    [(r) => (r.winner.transmission[0][0] = 1.2), /more light leaves/],
    [(r) => r.winner.transmission[0].pop(), /one power per scored output/],
    [(r) => r.journal.push({ ...r.journal[1], w0: 0.31 }), /exceed the budget/],
    [(r) => r.journal.shift(), /did not begin at the start/],
    [(r) => (r.journal[5].w1 = 9), /simulated shape 5: w1 is outside/],
    [(r) => (r.journal[5].loss_db = null), /needs a loss or the reasons/],
    [(r) => (r.parameters.w0 = worst.w0 + 0.001), /not the best shape/],
    [(r) => (r.evaluator = 'mine'), /evaluator/],
    [(r) => (r.goal = 'other'), /another goal/],
  ];
  for (const [edit, message] of cases) assert.throws(change(edit), message);
});
