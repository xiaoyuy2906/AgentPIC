import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { test } from 'node:test';
import {
  examChips,
  examTasks,
  judgeChip,
  judgeExam,
  judgeRevision,
  judgeTask,
  type Measured,
} from '../src/exam.js';
import { projectRoot } from '../src/paths.js';

const challenge = JSON.parse(
  await readFile(path.join(projectRoot, 'challenges/two_wavelengths/challenge.json'), 'utf8'),
);

test('a seed fixes the exam, and every task lies inside the stated ranges', () => {
  assert.deepEqual(examTasks(challenge, 'a'), examTasks(challenge, 'a'));
  assert.notDeepEqual(examTasks(challenge, 'a'), examTasks(challenge, 'b'));
  const orders = new Set<boolean>();
  for (let seed = 0; seed < 100; seed++)
    for (const { channels } of examTasks(challenge, `${seed}`)) {
      const [a, b] = channels.map((c) => c.wavelength_nm);
      orders.add(a < b);
      assert.ok(Math.min(a, b) >= 1510 && Math.max(a, b) <= 1590);
      assert.ok(Math.abs(a - b) >= 10 && Math.abs(a - b) <= 40);
      assert.deepEqual(
        channels.map((c) => c.output_port),
        ['out0', 'out1'],
      );
    }
  assert.equal(orders.size, 2);
});
test('a design passes on its simulated powers and heaters alone', () => {
  const [task] = examTasks(challenge, 'a');
  const good: Measured = {
    problems: [],
    heater_mw: 0,
    spectrum: task.channels.map((c) => ({ ...c, input_port: 'in0', power: 0.99 })),
  };
  const judged = (edit: (m: Measured) => void) => {
    const copy = structuredClone(good);
    edit(copy);
    return judgeTask(challenge, task, copy);
  };
  assert.ok(judged(() => {}).passed);
  const cases: [(m: Measured) => void, RegExp][] = [
    [(m) => (m.spectrum[1].power = 0.97), /97.0 % arrives/],
    [(m) => (m.spectrum[1].power = NaN), /arrives/],
    [(m) => (m.spectrum[1].power = 1.1), /arrives/],
    [(m) => (m.spectrum[1].output_port = 'out0'), /was not simulated/],
    [(m) => m.spectrum.pop(), /was not simulated/],
    [(m) => (m.heater_mw = 21), /21.0 mW/],
    [(m) => (m.heater_mw = NaN), /heaters take/],
    [(m) => m.problems.push('a check failed'), /a check failed/],
  ];
  for (const [edit, reason] of cases) {
    const outcome = judged(edit);
    assert.equal(outcome.passed, false);
    assert.match(outcome.reasons.join(), reason);
  }
});
test('nine of ten tasks meet the goal, eight do not, and none may be left out', () => {
  const outcomes = (passed: number) =>
    Array.from({ length: 10 }, (_, i) => ({
      passed: i < passed,
      powers: [],
      heater_mw: 0,
      reasons: [],
    }));
  assert.equal(judgeExam(challenge, outcomes(9)).met, true);
  assert.equal(judgeExam(challenge, outcomes(8)).met, false);
  assert.throws(() => judgeExam(challenge, outcomes(9).slice(1)), /every task/);
  assert.throws(() => judgeExam({ ...challenge, pass_rate: 0.5 }, outcomes(9)));
});

const made = JSON.parse(
  await readFile(path.join(projectRoot, 'challenges/two_wavelengths_made/challenge.json'), 'utf8'),
);
test('virtual chips spread as stated, differ from seed to seed and are not shown to the policy', () => {
  const chips = Array.from({ length: 200 }, (_, i) => examChips(made, `${i}`)).flat();
  for (const key of ['width_nm', 'thickness_nm', 'core_index'] as const) {
    const mean = chips.reduce((sum, c) => sum + c[key], 0) / chips.length;
    const sd = Math.sqrt(chips.reduce((sum, c) => sum + (c[key] - mean) ** 2, 0) / chips.length);
    assert.ok(Math.abs(mean) < 0.1 * made.fabrication[key], key);
    assert.ok(Math.abs(sd / made.fabrication[key] - 1) < 0.1, key);
  }
  assert.equal(new Set(chips.map((c) => c.seed)).size, chips.length);
  assert.deepEqual(Object.keys(examTasks(made, 'a')[0]), ['input_port', 'channels']);
  assert.deepEqual(examChips(challenge, 'a'), []);
});
const filter = JSON.parse(
  await readFile(path.join(projectRoot, 'challenges/ring_filter_made/challenge.json'), 'utf8'),
);
test('a filter task asks for one passband and for the neighbours on both sides', () => {
  for (let seed = 0; seed < 50; seed++)
    for (const { channels } of examTasks(filter, `${seed}`)) {
      assert.deepEqual(
        channels.map((c) => c.output_port),
        ['out1', 'out1', 'out1', 'out0', 'out0'],
      );
      const [middle, ...rest] = channels.map((c) => c.wavelength_nm);
      const spacing = rest[3] - middle;
      assert.ok(middle >= 1530 && middle <= 1570 && spacing >= 3 && spacing <= 8);
      const offsets = rest.map((w) => Number((w - middle).toFixed(6)));
      assert.deepEqual(offsets, [-0.05, 0.05, -spacing, spacing]);
    }
  assert.throws(() => examTasks({ ...filter, passband_nm: 3 }, 'a'), /narrower/);
});
test('a chip passes once its heaters are set, within their limits, and zero-shot is kept apart', () => {
  const [task] = examTasks(made, 'a');
  const cool = [{ power_mw: 100, rise_k: 200 }];
  const chip = { as_made: [0.5, 0.5], calibrated: [0.99, 0.99], phases: {} };
  const good = judgeChip(made, task, chip, cool);
  assert.deepEqual([good.passed, good.zero_shot], [true, false]);
  assert.equal(judgeChip(made, task, { ...chip, as_made: [0.96, 0.96] }, cool).zero_shot, true);
  const refused = (c: object, heaters = cool, problems: string[] = []) =>
    judgeChip(made, task, { ...chip, ...c }, heaters, problems).reasons.join();
  assert.match(refused({ calibrated: [0.99, 0.94] }), /94.0 % arrives/);
  assert.match(refused({ calibrated: [0.99, 1.2] }), /arrives/);
  assert.match(refused({}, [...cool, { power_mw: 60, rise_k: 10 }]), /160.0 mW/);
  assert.match(refused({}, [{ power_mw: 10, rise_k: 400 }]), /400 K hotter/);
  assert.match(refused({}, cool, ['a check failed']), /a check failed/);
  assert.throws(() => judgeChip(made, task, { ...chip, calibrated: [1] }, cool), /per channel/);
});
test('a revision stays only if it loses nothing earlier and gains something', () => {
  const rows = (earlier: boolean, before: boolean, after: boolean, count: number) =>
    Array.from({ length: count }, () => ({ earlier, before, after }));
  const same = [...rows(true, true, true, 5), ...rows(false, true, true, 10)];
  const size = { before: 100, after: 100 };
  const repaired = judgeRevision([...same, ...rows(true, false, true, 1)], size);
  assert.deepEqual([repaired.kept, repaired.passed.before, repaired.passed.after], [true, 15, 16]);
  const forgetful = [...same, ...rows(true, true, false, 1), ...rows(false, false, true, 5)];
  const verdict = judgeRevision(forgetful, size);
  assert.deepEqual([verdict.kept, verdict.lost], [false, 1]);
  assert.match(verdict.reasons.join(), /fewer of the earlier/);
  assert.equal(judgeRevision(same, size).kept, false);
  assert.equal(judgeRevision(same, { before: 100, after: 90 }).kept, true);
  assert.equal(judgeRevision([...same, ...rows(false, true, false, 1)], size).kept, false);
  // The ring filter's fourth version: better on the tasks it was written for, worse on new ones.
  const memorized = [...same, ...rows(true, false, true, 5), ...rows(false, true, false, 1)];
  const learnt = judgeRevision(memorized, size);
  assert.deepEqual([learnt.kept, learnt.passed.after > learnt.passed.before], [false, true]);
  assert.match(learnt.reasons.join(), /fewer of the new/);
  assert.throws(() => judgeRevision(rows(false, true, true, 20), size), /earlier tasks/);
  assert.throws(() => judgeRevision(rows(true, true, true, 20), size), /new ones/);
});
const splitter = JSON.parse(
  await readFile(path.join(projectRoot, 'challenges/splitter_made/challenge.json'), 'utf8'),
);
test('a splitter task asks for one share at three wavelengths, and too much light fails as well', () => {
  for (let seed = 0; seed < 50; seed++)
    for (const { channels } of examTasks(splitter, `${seed}`)) {
      const [low, middle, high] = channels.map((c) => c.wavelength_nm);
      assert.ok(middle - low === high - middle && middle - low >= 10 && middle - low <= 25);
      assert.equal(new Set(channels.map((c) => c.power)).size, 1);
      assert.ok(channels[0].power! >= 0.1 && channels[0].power! <= 0.9);
      assert.ok(channels.every((c) => c.output_port === 'out1'));
    }
  const [task] = examTasks(splitter, 'a');
  const wanted = task.channels[0].power!;
  const passes = (off: number) => {
    const powers = [wanted, wanted + off, wanted];
    const chip = { as_made: powers, calibrated: powers, phases: {} };
    const { passed, zero_shot } = judgeChip(splitter, task, chip, []);
    assert.equal(passed, zero_shot);
    return passed;
  };
  assert.deepEqual([0, 0.029, -0.029, 0.031, -0.031].map(passes), [true, true, true, false, false]);
  assert.throws(() => examTasks({ ...splitter, minimum_power: 0.9 }, 'a'), /either/);
  assert.throws(() => examTasks({ ...splitter, split: undefined }, 'a'), /either/);
  assert.throws(() => examTasks({ ...splitter, passband_nm: 1 }, 'a'), /without a passband/);
});
