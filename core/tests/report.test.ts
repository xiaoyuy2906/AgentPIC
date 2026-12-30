import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { projectRoot } from '../src/paths.js';
import { reportHTML, summaryText, type RunSummary } from '../src/report.js';
import { compile } from '../src/compiler.js';
import { Runtime } from '../src/runtime.js';
import type { LayoutResult } from '../src/contracts.js';
import { coupledLength, coupledShare, heaterPoint, loadPDK } from '../src/pdk.js';
import { drawnCellChecks } from '../src/verification.js';

const summary: RunSummary = {
  title: 'a<script>',
  input: 'in',
  wavelength_nm: 1550,
  outputs: [{ port: 'out', share: 0.5, sweep: [0.4, 0.5, 0.6] }],
  design: [{ label: 'Process', value: 'x & y' }],
  results: [],
  checks: { pass: 3, fail: [], not_run: ['foundry_signoff'] },
};
const chip = '<svg viewBox="0 0 1000 50"><path d="M0 0"/></svg>';

test('the report shows the drawn chip, the simulation and the checks that did not run', () => {
  const html = reportHTML(summary, [1549, 1550, 1551], chip);
  assert.ok(
    html.includes('<g id="chip"><path d="M0 0"/></g>') && html.includes('Left end, enlarged'),
  );
  assert.ok(html.includes('<polyline class="s0"') && html.includes('50.0 %'));
  assert.ok(html.includes('foundry_signoff') && html.includes('not measured'));
  assert.ok(!html.includes('a<script>') && html.includes('x &#38; y'));
});
test('a voltage curve gets its own plot, and a passive design has none', () => {
  const curve = {
    instance: 'line',
    wavelength_nm: 1550,
    input_port: 'in',
    output_ports: ['out'],
    voltage_v: [0, 1, 2],
    power: [[1], [0], [1]],
  };
  const html = reportHTML({ ...summary, curves: [curve] }, [1, 2, 3]);
  assert.ok(html.includes('id="voltage-0"') && html.includes('Voltage (V)'));
  assert.doesNotMatch(reportHTML(summary, [1, 2, 3]), /Voltage \(V\)/);
});
test('a failed check or an error is stated at the top', () => {
  const failed = { ...summary, checks: { ...summary.checks, fail: ['passivity'] } };
  for (const html of [reportHTML(failed, [1, 2, 3]), reportHTML(summary, [1, 2, 3], chip, 'boom')])
    assert.ok(html.includes('Not usable'));
});
test('labels of lines that end together stay apart and above the axis', () => {
  const outputs = ['a', 'b', 'c'].map((port) => ({ port, share: 0, sweep: [0, 0, 0] }));
  const html = reportHTML({ ...summary, outputs }, [1, 2, 3]);
  const y = [...html.matchAll(/class="name" x="\d+" y="([\d.]+)"/g)].map((m) => Number(m[1]));
  assert.deepEqual(y, [236, 250, 264]);
});
test('cautions and the reasons of checks that did not run reach the reader', () => {
  const cautioned = {
    ...summary,
    cautions: ['holds only while tuned'],
    headline: 'goal missed',
    checks: { ...summary.checks, not_run: ['signoff: no rules'] },
  };
  const run = { status: 'completed' as const, artifact_directory: 'd', artifacts: [], error: null };
  const text = summaryText(cautioned, run);
  assert.match(text, /^a<script>: goal missed\n {2}NOTE holds only while tuned/);
  assert.match(text, /not run {2}signoff: no rules/);
  const html = reportHTML(cautioned, [1, 2, 3], chip);
  assert.ok(html.includes('holds only while tuned') && html.includes('signoff: no rules'));
});
test('a tuned ring says that it must stay tuned and where its peak is', async () => {
  const runs = await mkdtemp(path.join(tmpdir(), 'agentpic-'));
  try {
    const runtime = new Runtime(runs);
    const design = await readFile(path.join(projectRoot, 'designs/ring_target.json'), 'utf8');
    const text = await runtime.summary(await runtime.run(JSON.parse(design)));
    assert.match(text!, /NOTE These results hold only while the tuning section/);
    assert.match(text!, /NOTE Computed with loss-free guides and couplers/);
    assert.match(text!, /its heater needs 1\d\d mW/);
    assert.match(text!, /heater of right_return would run 3\d\d °C hotter/);
    assert.match(text!, /nearest peak +1550 nm/);
    assert.match(text!, /lowest between peaks +11\.\d %/);
    assert.doesNotMatch(text!, /Do not make this layout/);
  } finally {
    await rm(runs, { recursive: true });
  }
});
test('a coupler drawn for another ratio fails, and one shape for every ratio is flagged', async () => {
  const read = async (name: string) =>
    compile(JSON.parse(await readFile(path.join(projectRoot, `designs/${name}.json`), 'utf8')));
  const ir = await read('mzi');
  const { coupling, ports } = ir.technology.components.ideal_coupler!;
  const layout = (length: number) =>
    ({
      ports: Object.fromEntries(
        ['splitter', 'combiner'].map((name) => [
          name,
          Object.fromEntries(
            ports.map((p) => {
              const [x, y] = p.position_um!;
              return [p.name, { center_um: [x > 0 ? x + length : x, y] }];
            }),
          ),
        ]),
      ),
    }) as unknown as LayoutResult;
  const half = coupledLength(coupling!, 0.5);
  assert.ok(Math.abs(coupledShare(coupling!, half, 1.55) - 0.5) < 1e-4);
  assert.equal(drawnCellChecks(ir, layout(half))[0].status, 'pass');
  assert.equal(drawnCellChecks(ir, layout(half + 0.1))[0].status, 'fail');
  assert.equal(drawnCellChecks(ir, { ports: {} } as LayoutResult)[0].status, 'fail');
  ir.technology.components.ideal_coupler!.coupling = null;
  assert.equal(drawnCellChecks(ir, layout(half))[0].status, 'not_run');
  for (const name of ['mzm', 'mzm_ltoi'])
    assert.deepEqual(drawnCellChecks(await read(name), layout(0)), [], name);
});
test('heater power follows the phase, only ever adds it, and is unknown without a model', () => {
  const pdk = loadPDK('sin_demo_v1');
  const { half_wave_power_mw: half, heater_rise_k_per_w_per_m: rise } =
    pdk.components.phase_shifter!.heating!;
  const at = (phase: number, length = 100) => heaterPoint(pdk, 'phase_shifter', phase, length)!;
  assert.equal(at(0).power_mw, 0);
  assert.ok(Math.abs(at(Math.PI).power_mw - half) < 1e-9);
  assert.ok(Math.abs(at(-Math.PI / 2).power_mw - 1.5 * half) < 1e-9);
  assert.ok(Math.abs(at(-2 * Math.PI).power_mw) < 1e-9);
  // Twice the length: the same power, half the temperature.
  assert.equal(at(1, 200).power_mw, at(1).power_mw);
  assert.ok(Math.abs(at(Math.PI).rise_k - 10 * half * rise) < 1e-9);
  assert.ok(Math.abs(at(1, 200).rise_k - at(1).rise_k / 2) < 1e-9);
  assert.equal(heaterPoint(pdk, 'waveguide', 1, 100), null);
});
test('a two-channel multiplexer sends each wavelength to its own output', async () => {
  const runs = await mkdtemp(path.join(tmpdir(), 'agentpic-'));
  try {
    const design = await readFile(path.join(projectRoot, 'designs/wdm_2ch.json'), 'utf8');
    const run = await new Runtime(runs).run(JSON.parse(design));
    assert.equal(run.status, 'completed', JSON.stringify(run));
    const spectrum = await readFile(path.join(run.artifact_directory, 'spectrum.csv'), 'utf8');
    const [head, ...rows] = spectrum
      .trim()
      .split(/\r?\n/)
      .map((line) => line.split(','));
    const column = (name: string) => head.indexOf(name);
    const power = (wavelength: number, output: string) =>
      Number(
        rows.find(
          (r) =>
            Number(r[column('wavelength_nm')]) === wavelength &&
            r[column('input_port')] === 'in0' &&
            r[column('output_port')] === output,
        )![column('power')],
      );
    assert.ok(power(1540, 'out0') > 0.99 && power(1540, 'out1') < 0.01);
    assert.ok(power(1560, 'out1') > 0.99 && power(1560, 'out0') < 0.01);
    const text = await readFile(path.join(run.artifact_directory, 'report.html'), 'utf8');
    assert.match(text, /1540 nm, in0 to out0/);
    assert.match(text, /1560 nm, in0 to out1/);
  } finally {
    await rm(runs, { recursive: true });
  }
});
