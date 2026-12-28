import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { test } from 'node:test';
import { projectRoot } from '../src/paths.js';
import { compileShapeCandidates, compileShapeGoal } from '../src/shape-goal.js';

const goal = JSON.parse(await readFile(path.join(projectRoot, 'goals/soi_crossing.json'), 'utf8'));
test('a shape goal must be complete and consistent before anything is searched', () => {
  assert.equal(compileShapeGoal(goal).strips.length, 2);
  for (const [change, message] of [
    [{ parameters: { ...goal.parameters, spare: [1, 2] } }, /spare is not used/],
    [{ parameters: { w0: [0.3, 2] } }, /Unknown shape parameter w1/],
    [{ outputs: [{ side: 'east', width_um: 0.5, target: 0.4 }] }, /add up to 1/],
    [{ outputs: [{ side: 'north', width_um: 0.5, target: 1 }] }, /Only east outputs/],
    [{ start: { ...goal.start, w1: 2.9 } }, /Start: w1 is outside/],
    [{ stack: { ...goal.stack, core_index: 1.2 } }, /core index/],
    [{ colour: 'red' }, /colour/],
  ] as const)
    assert.throws(() => compileShapeGoal({ ...goal, ...change }), message);
});
test('a mirrored shape is drawn on both sides and keeps clear of itself', async () => {
  const file = path.join(projectRoot, 'goals/soi_1x2.json');
  const branched = JSON.parse(await readFile(file, 'utf8'));
  const [ok, close] = compileShapeCandidates(branched, [
    branched.start,
    { ...branched.start, root_centre: 0.52 },
  ]);
  assert.deepEqual(ok.problems, []);
  assert.equal(ok.strips.length, branched.strips.length + 1);
  assert.equal(ok.strips.at(-1)!.stations[0].centre_um, -branched.start.root_centre);
  assert.match(close.problems.join(), /mirror image/);
  const lone = { ...branched, outputs: [{ side: 'east', centre_um: 1, width_um: 0.5, target: 1 }] };
  assert.throws(() => compileShapeGoal(lone), /mirrored outputs/);
});
test('shape candidates are resolved to numbers or rejected with reasons', () => {
  const good = { ...goal.start, w1: 1.4 };
  const wide = {
    ...goal,
    region_um: [6, 1.3],
    start: { w0: 1, w1: 1, w2: 1, w3: 1, w4: 0.8, w5: 0.7 },
  };
  const [ok, missing, extra, range, text] = compileShapeCandidates(goal, [
    good,
    { w2: 1 },
    { ...good, w9: 1 },
    { ...good, w2: 5 },
    { ...good, w1: 'wide' },
  ]);
  assert.deepEqual(ok.problems, []);
  assert.equal(ok.strips[0].stations[1].width_um, 1.4);
  assert.match(missing.problems.join(), /w1 is missing/);
  assert.match(extra.problems.join(), /w9 is not a parameter/);
  assert.match(range.problems.join(), /w2 is outside/);
  assert.notDeepEqual(text.problems, []);
  // The vertical strip of a flat region leaves it, whatever its widths.
  assert.throws(() => compileShapeGoal(wide), /outside the region/);
});
