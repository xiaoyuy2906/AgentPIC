import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { test } from 'node:test';
import { examTasks, judgeExam, judgeTask, type Measured } from '../src/exam.js';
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
