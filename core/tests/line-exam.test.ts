import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { test } from 'node:test';
import { judgeLine, lineTasks } from '../src/line-exam.js';
import { projectRoot } from '../src/paths.js';

const file = path.join(projectRoot, 'challenges/modulator_made/challenge.json');
const challenge = JSON.parse(await readFile(file, 'utf8'));

test('modulator tasks and chips stay inside the stated ranges, and a seed fixes them', () => {
  assert.deepEqual(lineTasks(challenge, 'a'), lineTasks(challenge, 'a'));
  const curve: [number, number][] = challenge.ideal_bandwidth_ghz;
  for (let seed = 0; seed < 50; seed++)
    for (const { task, chip } of lineTasks(challenge, `${seed}`)) {
      const v = task.maximum_half_wave_voltage_v;
      assert.ok(v >= 2.8 && v <= 6.2);
      const i = curve.findIndex(([at]) => at >= v);
      const [[v0, b0], [v1, b1]] = [curve[i - 1], curve[i]];
      const share = task.minimum_bandwidth_ghz / (b0 + ((b1 - b0) * (v - v0)) / (v1 - v0));
      assert.ok(share > 0.615 && share < 0.725, `${share}`);
      assert.ok(chip.efficiency >= 0.88 && chip.efficiency <= 1);
      assert.ok(chip.metal_resistance >= 1 && chip.metal_resistance <= 1.3);
      assert.ok(!('efficiency' in task));
    }
});
test('a modulator is judged on what its chip does, as made', () => {
  const task = {
    pdk: 'ltoi300',
    maximum_half_wave_voltage_v: 3,
    minimum_bandwidth_ghz: 40,
    maximum_loss_db: 1.2,
  };
  const good = { half_wave_voltage_v: 2.9, bandwidth_ghz: 45 };
  assert.ok(judgeLine(task, 'ltoi300', good, 0.8).passed);
  assert.ok(judgeLine(task, 'ltoi300', { ...good, bandwidth_ghz: null }, 0.8).passed);
  const refused = (chip: object, leaving = 0.8, pdk = 'ltoi300', problems: string[] = []) => {
    const outcome = judgeLine(task, pdk, { ...good, ...chip }, leaving, problems);
    assert.equal(outcome.passed, false);
    return outcome.reasons.join();
  };
  assert.match(refused({ half_wave_voltage_v: 3.1 }), /needs 3.10 V/);
  assert.match(refused({ bandwidth_ghz: 39 }), /39.0 GHz/);
  assert.match(refused({}, 0.7), /loses 1.55 dB/);
  assert.match(refused({}, 0), /loses/);
  assert.match(refused({}, 1.1), /loses/);
  assert.match(refused({}, 0.8, 'lnoi400'), /made in lnoi400/);
  assert.match(refused({}, 0.8, 'ltoi300', ['a check failed']), /a check failed/);
});
