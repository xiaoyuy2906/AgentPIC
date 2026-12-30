import { readFile, stat, realpath, readdir } from 'node:fs/promises';
import path from 'node:path';
import { z } from 'zod';
import {
  check,
  semanticChecks,
  endpointKey,
  canonical,
  sha256,
  validateIR,
  compile,
  backannotate,
} from './compiler.js';
import { pathIndex } from './design.js';
import {
  componentMode,
  hasFixedCell,
  uncalibratedSources,
  coupledShare,
  heaterPoint,
} from './pdk.js';
import { applyOperatingPoint, resolveVariables } from './tuning.js';
import { verifyTuning } from './tuning-verification.js';
import {
  EngineeringIRSchema,
  LayoutResultSchema,
  SimulationResultSchema,
  TuningResultSchema,
  VoltageCurveSchema,
  type EngineeringIR,
  type LayoutResult,
  type CheckResult,
  type RunResult,
  type SimulationResult,
  type VoltageCurve,
  type VerificationReport,
  VerificationReportSchema,
} from './contracts.js';
import { PythonBackend, type ScientificBackend } from './backends.js';
const limitations = (ir: EngineeringIR | null) => [
  ...(ir
    ? uncalibratedSources(ir.technology)
    : ['PDK unknown: the engineering IR could not be read.']),
  'No bend loss, manufacturing variation or thermal model.',
  'Pin-based LVS with geometry checks is not full foundry LVS; no foundry signoff rule deck.',
];
export const readJSON = async (file: string) => JSON.parse(await readFile(file, 'utf8')) as unknown;
export const controlSettings = (ir: EngineeringIR) =>
  Object.fromEntries(
    ir.netlist.instances.flatMap((i): [string, Record<string, unknown>][] => {
      if (i.voltage_control) {
        const model = ir.technology.electrodes[i.voltage_control.electrodes]!.modulation!;
        const half = (model.single_arm_vpi_length_v_cm * 1e4) / (2 * i.length_um!);
        return [
          [
            i.name,
            {
              ...i.voltage_control,
              reference_wavelength_um: model.reference_wavelength_um,
              push_pull_half_wave_voltage_v: half,
              electrical_mapping: model.source.kind,
            },
          ],
        ];
      }
      if (!i.phase_control) return [];
      const { phase_rad, active_length_um } = i.phase_control;
      const heater = heaterPoint(ir.technology, i.kind, phase_rad, active_length_um);
      return [
        [
          i.name,
          {
            ...i.phase_control,
            reference_wavelength_um: componentMode(ir.technology, 'phase_shifter')!
              .reference_wavelength_um,
            ...(heater
              ? {
                  heater_power_mw: heater.power_mw,
                  heater_rise_k: heater.rise_k,
                  electrical_mapping: ir.technology.components[i.kind]!.heating!.source.kind,
                }
              : { electrical_mapping: 'not_calibrated' }),
          },
        ],
      ];
    }),
  );
function physicalChecks(ir: EngineeringIR, layout: LayoutResult): CheckResult[] {
  const edgeKey = (e: {
    a: { instance: string; port: string };
    b: { instance: string; port: string };
  }) => [endpointKey(e.a), endpointKey(e.b)].sort().join('|');
  const actual = layout.extracted_circuit;
  const graphOK =
    canonical(ir.netlist.connections.map(edgeKey).sort()) ===
      canonical(actual.connections.map(edgeKey).sort()) &&
    canonical(ir.netlist.ports) === canonical(actual.ports) &&
    canonical(
      ir.netlist.instances
        .map((i) => [i.name, i.ports.map((p) => `${p.name}:${p.domain}`).sort()])
        .sort(),
    ) ===
      canonical(
        actual.instances
          .map((i) => [i.name, i.ports.map((p) => `${p.name}:${p.domain}`).sort()])
          .sort(),
      );
  let error = 0,
    aligned = ir.netlist.instances.every((i) =>
      i.ports.every((p) => layout.ports[i.name]?.[p.name]?.domain === p.domain),
    );
  for (const edge of ir.netlist.connections) {
    const a = layout.ports[edge.a.instance]?.[edge.a.port],
      b = layout.ports[edge.b.instance]?.[edge.b.port];
    if (!a || !b) {
      aligned = false;
      continue;
    }
    error = Math.max(
      error,
      Math.hypot(a.center_um[0] - b.center_um[0], a.center_um[1] - b.center_um[1]),
      Math.abs(a.width_um - b.width_um),
    );
    aligned &&=
      Math.abs(((((a.orientation_deg - b.orientation_deg) % 360) + 360) % 360) - 180) < 1e-6;
  }
  const lengths = Object.fromEntries(
    Object.entries(layout.centerlines_um).map(([name, p]) => [
      name,
      p.slice(1).reduce((sum, q, i) => sum + Math.hypot(q[0] - p[i][0], q[1] - p[i][1]), 0),
    ]),
  );
  const lengthError = Math.max(
    0,
    ...ir.netlist.instances
      .filter((i) => !hasFixedCell(i.kind))
      .map((i) => Math.abs(lengths[i.name] - (i.length_um ?? NaN))),
  );
  const index = pathIndex(ir);
  const length = (p: string) => lengths[index.get(p) ?? ''] ?? NaN;
  const constraints = (ir.specification.layout?.constraints ?? []).map((c) => {
    const actual = c.kind === 'length' ? length(c.instance) : length(c.a) - length(c.b);
    return { ...c, actual_um: actual, error_um: Math.abs(actual - c.value_um) };
  });
  return [
    check(
      'layout_netlist_agreement',
      graphOK,
      'Backend-neutral extracted circuit matches intended topology.',
    ),
    check(
      'physical_port_alignment',
      aligned && error <= 0.001,
      'Connected ports coincide, widths match and orientations oppose.',
      { maximum_error_um: error },
    ),
    check(
      'physical_length_backannotation',
      ir.layout_resolved && lengthError <= 0.001,
      'Independent centerline sums match simulation lengths.',
      { maximum_error_um: lengthError },
    ),
    ...(constraints.length
      ? [
          check(
            'layout_constraints',
            constraints.every((c) => c.error_um <= c.tolerance_um),
            'Measured path lengths satisfy every declared layout constraint.',
            { constraints },
          ),
        ]
      : []),
  ];
}
/** Does each drawn coupler give the ratio it was simulated with? Its straight length is measured
 * between its ports and turned back into a ratio. A process with one shape for a range of ratios
 * cannot answer: that layout shows size and routing but would not work as simulated. */
export function drawnCellChecks(ir: EngineeringIR, layout: LayoutResult): CheckResult[] {
  const unknown: Record<string, number> = {};
  const measured: Record<string, { asked: number; drawn: number; length_um: number }> = {};
  for (const i of ir.netlist.instances) {
    if (!hasFixedCell(i.kind) || i.coupling_ratio == null) continue;
    const component = ir.technology.components[i.kind];
    const coupling = component?.coupling;
    if (coupling) {
      const span = (xy: (port: string) => number[] | null | undefined) => {
        const [from, to] = ['o1', 'o4'].map(xy);
        return from && to ? Math.hypot(to[0] - from[0], to[1] - from[1]) : NaN;
      };
      const length =
        span((p) => layout.ports[i.name]?.[p]?.center_um) -
        span((p) => component.ports.find((q) => q.name === p)?.position_um);
      measured[i.name] = {
        asked: i.coupling_ratio,
        drawn: coupledShare(coupling, length, coupling.design_wavelength_um),
        length_um: length,
      };
      continue;
    }
    const [low, high] = component?.validity.parameters.coupling_ratio ?? [];
    if (low !== high) unknown[i.name] = i.coupling_ratio;
  }
  if (Object.keys(unknown).length)
    return [
      {
        id: 'drawn_cells_match_models',
        status: 'not_run',
        detail:
          'The process has one drawn coupler shape for every power ratio, and which ratio it really gives is unknown.',
        evidence: { coupling_ratios: unknown },
      },
    ];
  const cells = Object.values(measured);
  return cells.length
    ? [
        check(
          'drawn_cells_match_models',
          cells.every((c) => c.length_um >= -0.001 && Math.abs(c.drawn - c.asked) <= 0.001),
          'The straight length drawn in each coupler gives the power ratio it was simulated with.',
          { couplers: measured },
        ),
      ]
    : [];
}
export const voltageDriven = (ir: EngineeringIR) =>
  ir.netlist.instances.some((i) => i.voltage_control);
/** At the voltage applied in the design, each curve must pass through the simulated spectrum. */
export function voltageCurveChecks(
  ir: EngineeringIR,
  curves: VoltageCurve[],
  simulation: SimulationResult,
): CheckResult[] {
  const driven = ir.netlist.instances.filter((i) => i.voltage_control);
  let error = 0;
  for (const curve of curves) {
    const at = curve.voltage_v.indexOf(
      driven.find((i) => i.name === curve.instance)?.voltage_control?.voltage_v ?? NaN,
    );
    const k = simulation.wavelength_nm.findIndex((w) => Math.abs(w - curve.wavelength_nm) < 1e-9);
    const input = simulation.ports.indexOf(curve.input_port);
    curve.output_ports.forEach((port, i) => {
      const o = simulation.ports.indexOf(port);
      const real = simulation.s_real[k]?.[o]?.[input] ?? NaN;
      const imaginary = simulation.s_imag[k]?.[o]?.[input] ?? NaN;
      const difference = Math.abs((curve.power[at]?.[i] ?? NaN) - real ** 2 - imaginary ** 2);
      // NaN, from anything that is missing, must not pass for a small error.
      error = Number.isNaN(difference) ? Infinity : Math.max(error, difference);
    });
  }
  const complete =
    canonical(curves.map((c) => c.instance).sort()) === canonical(driven.map((i) => i.name).sort());
  return [
    check(
      'voltage_curve_meets_spectrum',
      complete && error < 1e-9,
      'Every voltage-driven line has a curve, equal to the simulated spectrum at the applied voltage.',
      { max_power_error: Number.isFinite(error) ? error : null },
    ),
  ];
}
export const layoutNotRunChecks = (): CheckResult[] => [
  {
    id: 'layout_generation',
    status: 'not_run',
    detail: 'No layout plan was executed, so no GDS was generated.',
    evidence: {},
  },
  {
    id: 'layout_verification',
    status: 'not_run',
    detail:
      'No physical layout, extracted connectivity, DRC or measured path lengths are available.',
    evidence: {},
  },
];
export function report(ir: EngineeringIR | null, checks: CheckResult[]): VerificationReport {
  for (const [id, detail] of [
    ['measurement_validation', 'No fabricated-device measurements supplied.'],
    ['foundry_signoff', 'No foundry PDK/signoff checks available.'],
  ])
    checks.push({ id, status: 'not_run', detail, evidence: {} });
  return VerificationReportSchema.parse({
    design_id: ir?.design_id ?? 'unknown',
    status: checks.some((c) => c.status === 'fail') ? 'failed' : 'passed_with_limitations',
    checks,
    limitations: limitations(ir),
  });
}
export async function verifyArtifacts(
  directory: string,
  backend: ScientificBackend = new PythonBackend(),
  artifacts?: RunResult['artifacts'],
): Promise<VerificationReport> {
  const checks: CheckResult[] = [];
  let read: EngineeringIR | null = null;
  if (artifacts) {
    const mismatches: string[] = [];
    for (const artifact of artifacts) {
      try {
        const file = path.join(directory, artifact.name);
        if (
          path.basename(artifact.name) !== artifact.name ||
          path.dirname(await realpath(file)) !== (await realpath(directory)) ||
          (await stat(file)).size !== artifact.size_bytes ||
          sha256(await readFile(file)) !== artifact.sha256
        )
          mismatches.push(artifact.name);
      } catch {
        mismatches.push(artifact.name);
      }
    }
    checks.push(
      check(
        'artifact_integrity',
        mismatches.length === 0,
        'Artifacts match the recorded SHA-256 inventory.',
        { mismatches },
      ),
    );
  }
  try {
    const ir = EngineeringIRSchema.parse(
      await readJSON(path.join(directory, 'engineering_ir.json')),
    );
    read = ir;
    checks.push(...semanticChecks(ir));
    if (Object.keys(controlSettings(ir)).length)
      checks.push(
        check(
          'control_artifact_consistency',
          canonical(await readJSON(path.join(directory, 'controls.json'))) ===
            canonical(controlSettings(ir)),
          'Exported optical controls and calibration boundary match engineering intent.',
        ),
      );
    if (ir.hierarchy)
      checks.push(
        check(
          'hierarchy_artifact_consistency',
          canonical(await readJSON(path.join(directory, 'hierarchy.json'))) ===
            canonical(ir.hierarchy) &&
            canonical(await readJSON(path.join(directory, 'instance-paths.json'))) ===
              canonical(ir.instance_paths),
          'Exported hierarchy and primitive source paths match the resolved engineering IR.',
        ),
      );
    const simulation = SimulationResultSchema.parse(
      await readJSON(path.join(directory, 'simulation.json')),
    );
    checks.push(
      check(
        'netlist_artifact_consistency',
        canonical(await readJSON(path.join(directory, 'netlist.json'))) === canonical(ir.netlist),
        'Exported netlist equals resolved IR.',
      ),
    );
    // Every derived workflow state must be rebuildable from the submitted design.
    const compiled = compile(ir.specification);
    const layout = ir.specification.layout
      ? LayoutResultSchema.parse(await readJSON(path.join(directory, 'layout.json')))
      : null;
    const expected = layout ? backannotate(compiled, layout) : compiled;
    const before = ir.specification.tuning
      ? EngineeringIRSchema.parse(await readJSON(path.join(directory, 'pre-tuning-ir.json')))
      : null;
    checks.push(
      check(
        'workflow_state_consistency',
        canonical(await readJSON(path.join(directory, 'specification.json'))) ===
          canonical(ir.specification) &&
          canonical(await readJSON(path.join(directory, 'compiled_ir.json'))) ===
            canonical(compiled) &&
          canonical(before ?? ir) === canonical(expected),
        'Specification, compiled IR, measured pre-tuning state and final IR are rebuilt from the submitted design.',
      ),
    );
    if (layout) checks.push(...physicalChecks(ir, layout), ...drawnCellChecks(ir, layout));
    else
      checks.push(
        check(
          'layout_boundary',
          !(await readdir(directory)).some(
            (name) => name.endsWith('.gds') || name === 'layout.json',
          ),
          'A design without a layout plan exports no physical artifacts.',
        ),
        ...layoutNotRunChecks(),
      );
    if (before) {
      const tuning = TuningResultSchema.parse(await readJSON(path.join(directory, 'tuning.json')));
      checks.push(...verifyTuning(ir, before, tuning, simulation));
      checks.push(
        ...(backend.verifyTuning
          ? await backend.verifyTuning(ir, tuning)
          : [check('tuning_trace_reference', false, 'Independent tuning verifier unavailable.')]),
      );
    }
    // Runs from before the curves existed have no such file and are not faulted for it.
    const curves = (await readdir(directory)).includes('voltage_curves.json')
      ? z
          .array(VoltageCurveSchema)
          .parse(await readJSON(path.join(directory, 'voltage_curves.json')))
      : null;
    if (curves) checks.push(...voltageCurveChecks(ir, curves, simulation));
    const [optical, geometry, driven] = await Promise.all([
      backend.verifySimulation(ir, simulation),
      layout ? backend.verifyGeometry(ir, layout, directory) : [],
      curves && backend.verifyVoltageCurves ? backend.verifyVoltageCurves(ir, curves) : [],
    ]);
    checks.push(...optical, ...geometry, ...driven);
  } catch (error) {
    checks.push(check('artifact_read_or_validation', false, String(error)));
  }
  return report(read, checks);
}
export async function simulateCircuit(
  input: unknown,
  backend: ScientificBackend = new PythonBackend(),
) {
  let ir = validateIR(input);
  const before = structuredClone(ir);
  let tuning = null;
  if (ir.specification.tuning) {
    if (ir.operating_point)
      throw new Error(
        'Submit unresolved compiled IR to tune; use verify_run for persisted operating-point evidence.',
      );
    if (!backend.optimize) throw new Error('Backend does not support target tuning');
    tuning = TuningResultSchema.parse(await backend.optimize(ir, resolveVariables(ir)));
    ir = validateIR(applyOperatingPoint(ir, tuning.controls));
  }
  const simulation = await backend.simulate(ir);
  return {
    ir,
    tuning,
    simulation,
    verification: report(ir, [
      ...semanticChecks(ir),
      ...layoutNotRunChecks(),
      ...(await backend.verifySimulation(ir, simulation)),
      ...(tuning ? verifyTuning(ir, before, tuning, simulation) : []),
      ...(tuning
        ? backend.verifyTuning
          ? await backend.verifyTuning(ir, tuning)
          : [check('tuning_trace_reference', false, 'Independent tuning verifier unavailable.')]
        : []),
    ]),
  };
}
