import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { test } from 'node:test';
import { compileLineCandidates, compileLineGoal } from '../src/line-goal.js';
import { projectRoot } from '../src/paths.js';

const goal = JSON.parse(
  await readFile(path.join(projectRoot, 'goals/ltoi_100_gbaud.json'), 'utf8'),
);
test('a line goal compiles its design and refuses what it cannot search', () => {
  const compiled = compileLineGoal(goal);
  assert.equal(compiled.electrodes, 'cpw_22_6');
  assert.equal(compiled.goal.load_ohm, 50);
  for (const [change, message] of [
    [{ gap_um: [7, 6] }, /must be ordered/],
    [{ maximum_reflection_db: 3 }, /maximum_reflection_db/],
    [{ length_um: [500, 9000] }, /validity/],
    [{ colour: 'red' }, /colour/],
  ] as const)
    assert.throws(() => compileLineGoal({ ...goal, ...change }), message);
});
test('line candidates outside the goal, the PDK or the schema are rejected with reasons', () => {
  const good = { signal_width_um: 16, gap_um: 6 };
  const problems = compileLineCandidates(goal, [
    good,
    { ...good, gap_um: 4 },
    { ...good, signal_width_um: 100 },
    { ...good, extra: 1 },
    'text',
  ]).map((c) => c.problems.join());
  assert.equal(problems[0], '');
  assert.match(problems[1], /from the guide/);
  assert.match(problems[2], /outside the goal/);
  assert.match(problems[3], /extra/);
  assert.notEqual(problems[4], '');
});
