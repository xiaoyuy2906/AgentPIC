import test from 'node:test';
import assert from 'node:assert/strict';
import {
  crossSectionProblems,
  electrodeProblems,
  loadPDK,
  uncalibratedSources,
} from '../src/pdk.js';
import path from 'node:path';
import { compile } from '../src/compiler.js';
import type { VerificationReport, VoltageCurve } from '../src/contracts.js';
import { voltageCurveChecks } from '../src/verification.js';
import { modulator } from '../../designs/templates.js';
import { checked, json, power, tempRuntime } from './helpers.js';

test('a uniaxial core states its optic axis, its Pockels data and a rib thinner than its core', () => {
  const pdk = loadPDK('lnoi400');
  assert.deepEqual(crossSectionProblems(pdk), []);
  const film = pdk.materials.lithium_niobate;
  assert.ok(film.model === 'uniaxial_sellmeier' && film.electro_optic && film.static_permittivity);
  assert.equal(film.electro_optic.condition, film.static_permittivity.condition);
  const rib = pdk.cross_sections.rwg2500;
  for (const [change, problem] of [
    [{ optic_axis: null }, /must state an optic axis/],
    [{ slab_thickness_um: 0.4 }, /slab must be thinner/],
    [{ slab_width_um: 2 }, /slab must exist and be wider/],
  ] as const) {
    const altered = { ...pdk, cross_sections: { rwg2500: { ...rib, ...change } } };
    assert.match(crossSectionProblems(altered).join(), problem);
  }
});
test('electrodes need a conductor, a known electro-optic guide and clearance from it', () => {
  const pdk = loadPDK('lnoi400');
  assert.deepEqual(electrodeProblems(pdk), []);
  const line = pdk.electrodes.cpw_10_4;
  for (const [change, problem] of [
    [{ layer: 'absent' }, /unknown layer/],
    [{ material: 'silicon_dioxide' }, /need a conductor/],
    [{ cross_section: 'absent' }, /unknown cross-section/],
    [{ height_um: 0.3, gap_um: 2 }, /overlap the guide/],
    [{ height_um: 0.1 }, /overlap the unetched film/],
  ] as const)
    assert.match(
      electrodeProblems({ ...pdk, electrodes: { line: { ...line, ...change } } }).join(),
      problem,
    );
  assert.ok(uncalibratedSources(pdk).some((s) => s.includes('electrodes cpw_10_4 modulation')));
});
test('a voltage-driven line needs its own control, known electrodes and a voltage in range', () => {
  const line = (input: any) => input.circuit.instances.find((i: any) => i.name === 'line');
  compile(modulator());
  for (const [edit, problem] of [
    [(l: any) => (l.voltage_control = null), /line/],
    [(l: any) => (l.voltage_control.electrodes = 'absent'), /has no electrodes absent/],
    [(l: any) => (l.voltage_control.voltage_v = 11), /voltage_v/],
    [(l: any) => (l.length_um = 500), /length_um/],
  ] as const) {
    const input = structuredClone(modulator());
    edit(line(input));
    assert.throws(() => compile(input), problem);
  }
});
test('the modulator layout completes and its light follows the voltage', async () => {
  const { runtime } = await tempRuntime('modulator');
  const run = await runtime.run(modulator());
  assert.equal(run.status, 'completed', run.error ?? '');
  const file = (name: string) => json(path.join(run.artifact_directory, name));
  const report: VerificationReport = await file('verification.json');
  for (const id of [
    'independent_circuit_agreement',
    'modulation_characterization',
    'mode_characterization',
    'electrode_line_geometry',
    'electrode_line_terminals',
    'electrode_probe_pads',
    'guides_clear_of_electrodes',
    'etched_film_coverage',
    'gds_polygon_size',
    'lvs_connectivity',
    'voltage_curve_meets_spectrum',
    'independent_voltage_curve_agreement',
  ])
    assert.equal(checked(report, id)?.status, 'pass', id);
  assert.equal(checked(report, 'lossless_power_balance')?.status, 'not_run');
  const control = (await file('controls.json')).line;
  assert.equal(control.electrical_mapping, 'characterization');
  // 5.573 V·cm for one arm, two arms, 1 cm.
  assert.ok(Math.abs(control.push_pull_half_wave_voltage_v - 2.7865) < 1e-9);

  const ir = await file('engineering_ir.json');
  const curves: VoltageCurve[] = await file('voltage_curves.json');
  const [curve] = curves;
  const half = curve.voltage_v.findIndex((v) => Math.abs(v - 2.7865) < 1e-9);
  const dark = curve.output_ports.indexOf('out1');
  // Two equal couplers that pass the powers bar and cross, and 0.2 dB/cm over the 11.1 mm between:
  // out0 gets (bar - cross)² + 4 bar cross sin², out1 the rest of (bar + cross)².
  const { bar, cross } = loadPDK('lnoi400').components.ideal_coupler!.splitting!;
  const [b, c] = [bar[1]!, cross[1]!];
  const guide = 10 ** -0.0219;
  const expected = (fraction: number) => {
    const swing = Math.sin((Math.PI * fraction) / 2) ** 2;
    return [(b - c) ** 2 + 4 * b * c * swing, 4 * b * c * (1 - swing)].map((p) => p * guide);
  };
  assert.ok(curve.power[half][dark] < 1e-6);
  assert.ok(Math.abs(curve.power[0][dark] - expected(0)[1]) < 0.0005);
  const simulation = await file('simulation.json');
  const verdict = (c: VoltageCurve[]) => voltageCurveChecks(ir, c, simulation)[0].status;
  assert.equal(verdict(curves), 'pass');
  const applied = curve.voltage_v.indexOf(control.voltage_v);
  for (const damage of [
    (c: VoltageCurve) => (c.power[applied][dark] += 1e-6),
    (c: VoltageCurve) => (c.voltage_v[applied] += 1e-6),
    (c: VoltageCurve) => (c.wavelength_nm += 0.5),
    (c: VoltageCurve) => (c.output_ports[dark] = 'absent'),
    (c: VoltageCurve) => (c.instance = 'other'),
  ]) {
    const damaged = structuredClone(curve);
    damage(damaged);
    assert.equal(verdict([damaged]), 'fail');
  }
  assert.equal(verdict([]), 'fail');
  // Away from the applied voltage only the independent solution can tell.
  const altered = structuredClone(curve);
  altered.power[half][dark] += 1e-3;
  assert.equal(verdict([altered]), 'pass');
  const [independent] = await runtime.backend.verifyVoltageCurves!(ir, [altered]);
  assert.equal(independent.status, 'fail');
  for (const fraction of [0, 0.25, 1, -0.5]) {
    const at = structuredClone(ir);
    const voltage = fraction * control.push_pull_half_wave_voltage_v;
    for (const circuit of [at.netlist, at.specification.circuit])
      circuit.instances.find((i: any) => i.name === 'line').voltage_control.voltage_v = voltage;
    const sim = await runtime.backend.simulate(at);
    const middle = (sim.wavelength_nm.length - 1) / 2;
    const found = ['out0', 'out1'].map((port) => power(sim, port, 'in0', middle));
    const wanted = expected(fraction);
    found.forEach((p, i) => assert.ok(Math.abs(p - wanted[i]) < 0.0005, `${fraction}: ${p}`));
    const share = (powers: number[]) => powers[0] / (powers[0] + powers[1]);
    assert.ok(Math.abs(share(found) - share(wanted)) < 1e-6);
  }
});
test('a lithium tantalate modulator needs no engine change and pays for light in its metal', async () => {
  const { runtime } = await tempRuntime('tantalate');
  const input = modulator({ name: 'tantalate', pdk: 'ltoi300', electrodes: 'cpw_22_6', bias: 0 });
  const run = await runtime.run(input);
  assert.equal(run.status, 'completed', run.error ?? '');
  const file = (name: string) => json(path.join(run.artifact_directory, name));
  const report: VerificationReport = await file('verification.json');
  assert.deepEqual(
    report.checks.filter((c) => c.status === 'fail'),
    [],
  );
  const sim = await file('simulation.json');
  const total = ['out0', 'out1']
    .map((port) => power(sim, port, 'in0', (sim.wavelength_nm.length - 1) / 2))
    .reduce((a, b) => a + b);
  const pdk = loadPDK('ltoi300');
  const line = pdk.electrodes.cpw_22_6!.modulation!;
  // Each of the two couplers passes the sum of its simulated powers at 1550 nm.
  const { bar, cross } = pdk.components.ideal_coupler!.splitting!;
  const couplers = -20 * Math.log10(bar[1]! + cross[1]!);
  // The guide itself loses 0.2 dB/cm over 1 cm and 0.5 dB/cm over the 0.92 mm of access guide.
  const guide = 0.2 + 0.5 * 0.0924;
  const loss = -10 * Math.log10(total);
  assert.ok(Math.abs(loss - couplers - guide - line.metal_loss_db_per_cm) < 0.002);
});
