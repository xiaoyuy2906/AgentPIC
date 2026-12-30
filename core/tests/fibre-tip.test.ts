import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { test } from 'node:test';
import { compileTipGoal, judgeTipScan } from '../src/fibre-tip.js';
import { projectRoot } from '../src/paths.js';

const goal = JSON.parse(
  await readFile(path.join(projectRoot, 'goals/ltoi_fibre_tip.json'), 'utf8'),
);
const widths = compileTipGoal(goal).widths_um;
/** A scan whose loss in dB is given by a function of the width. */
const scan = (lossOf: (w: number) => number, index = 1.5) => {
  const tips = widths.map((width_um) => ({
    width_um,
    effective_index: index,
    overlap: 10 ** (-lossOf(width_um) / 10),
  }));
  return {
    cladding_index: 1.444,
    grid_um: 0.03,
    tips,
    finer_grid_um: 0.02,
    finer: structuredClone(tips),
  };
};

test('a fibre goal is checked against the process before anything is solved', () => {
  assert.equal(compileTipGoal(goal).thickness_um, 0.12);
  assert.ok(widths[0] === 0.25 && widths.at(-1) === 2.05);
  const cases: [object, RegExp][] = [
    [{ tip_width_um: [0.2, 1] }, /minimum width/],
    [{ cross_section: 'none' }, /Unknown cross-section/],
    [{ wavelength_um: 8 }, /range of a material/],
    [{ width_error_um: 0.001 }, /60 times/],
    [{ loss: 1 }, /loss/],
  ];
  for (const [change, message] of cases)
    assert.throws(() => compileTipGoal({ ...goal, ...change }), message);
});
test('the chosen tip is the one that survives the width error, not the best on paper', () => {
  // A sharp dip at 0.4 µm beats the broad one at 1 µm only when the width is exact.
  const lossOf = (w: number) => (Math.abs(w - 0.4) < 0.01 ? 0.05 : 0.2 + (w - 1) ** 2);
  const result = judgeTipScan(goal, scan(lossOf));
  assert.equal(result.tip_width_um, 1);
  assert.ok(result.meets_goal && result.worst_loss_db > result.loss_db);
  assert.equal(judgeTipScan({ ...goal, maximum_loss_db: 0.1 }, scan(lossOf)).meets_goal, false);
});
test('a scan that is incomplete, unguided or not converged is refused', () => {
  const lossOf = (w: number) => 0.2 + (w - 1) ** 2;
  const change = (edit: (s: ReturnType<typeof scan>) => void) => {
    const s = scan(lossOf);
    edit(s);
    return () => judgeTipScan(goal, s);
  };
  assert.throws(
    change((s) => s.tips.pop()),
    /requested widths/,
  );
  assert.throws(
    change((s) => (s.finer = [])),
    /finer grid/,
  );
  assert.throws(
    change((s) => s.finer.forEach((t) => (t.overlap *= 0.95))),
    /changes by/,
  );
  assert.throws(
    change((s) => (s.tips[3].overlap = 1.2)),
    /overlap/,
  );
  assert.throws(() => judgeTipScan(goal, scan(lossOf, 1.44)), /guides light/);
});
