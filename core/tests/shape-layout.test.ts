import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { projectRoot } from '../src/paths.js';
import { compileShapeGoal } from '../src/shape-goal.js';
import { judgeShapeLayout, layoutShape } from '../src/shape-layout.js';

const read = async (file: string) =>
  JSON.parse(await readFile(path.join(projectRoot, file), 'utf8'));
const input = await read('goals/soi_crossing.json');
const stored = await read('docs/data/soi_crossing.search.json');
const good = {
  drawing_problems: [],
  difference_um2: 0,
  width_violations: 0,
  space_violations: 0,
  pieces: 1,
  size_um: [8, 8],
  port_widths_um: { in: 0.5, out0: 0.5, out1: 0.5, out2: 0.5 },
};

test('each fault measured on the file fails its own check', () => {
  const goal = compileShapeGoal(input);
  const failed = (change: object) => {
    const checks = judgeShapeLayout(goal, { ...good, ...change });
    return Object.keys(checks).filter((k) => !checks[k]);
  };
  assert.deepEqual(failed({}), []);
  assert.deepEqual(failed({ drawing_problems: ['x'] }), ['drawn_without_problems']);
  assert.deepEqual(failed({ difference_um2: 0.01 }), ['layout_is_the_simulated_shape']);
  assert.deepEqual(failed({ width_violations: 1 }), ['minimum_width']);
  assert.deepEqual(failed({ space_violations: 1 }), ['minimum_spacing']);
  assert.deepEqual(failed({ pieces: 2 }), ['one_connected_piece']);
  for (const widths of [{ in: 0.5 }, { ...good.port_widths_um, out1: 0.4 }])
    assert.deepEqual(failed({ port_widths_um: widths }), ['ports_reach_the_edge']);
  assert.throws(() => failed({ accepted: true }), /accepted/);
});
test('the stored splitter becomes a layout that meets its goal', async () => {
  const runs = await mkdtemp(path.join(tmpdir(), 'agentpic-'));
  try {
    const run = await layoutShape(
      await read('goals/soi_1x2_broadband.json'),
      await read('docs/data/soi_1x2_broadband.search.json'),
      runs,
    );
    assert.equal(run.status, 'completed');
    assert.match(run.text.split('\n')[0], /goal met/);
    const gds = await readFile(path.join(run.artifact_directory, 'design.gds'));
    assert.equal(gds.subarray(0, 4).toString('hex'), '00060002');
  } finally {
    await rm(runs, { recursive: true });
  }
});
test('a stored search becomes a layout and a report that says the goal was missed', async () => {
  const runs = await mkdtemp(path.join(tmpdir(), 'agentpic-'));
  try {
    const run = await layoutShape(input, stored, runs);
    assert.equal(run.status, 'completed');
    assert.match(run.text.split('\n')[0], /goal was missed/);
    assert.match(run.text, /NOTE Light leaking/);
    const html = await readFile(path.join(run.artifact_directory, 'report.html'), 'utf8');
    assert.ok(html.includes('missed') && html.includes('foundry_drc'));
    // A shape that was not simulated cannot be passed off as the winner.
    const other = structuredClone(stored);
    other.outline_um[0] = other.outline_um[0].map(([x, y]: number[]) => [x, y * 1.02]);
    assert.equal((await layoutShape(input, other, runs)).status, 'failed');
  } finally {
    await rm(runs, { recursive: true });
  }
});
