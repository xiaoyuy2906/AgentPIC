/** PDK data files in pdks/ hold every process fact; the engine hard-codes none of them. */
import { readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import type { z } from 'zod';
import { check } from './check.js';
import { canonical } from './json.js';
import { projectRoot } from './paths.js';
import {
  PDKSchema,
  type CheckResult,
  type CouplingSchema,
  type EngineeringIR,
  type PDK,
} from './contracts.js';

const directory = () => path.join(projectRoot, 'pdks');
// PDK names cannot contain dots, so evidence files such as <pdk>.<section>.characterization.json
// that share the directory are never listed as processes.
export const listPDKs = () =>
  readdirSync(directory())
    .filter((f) => /^[a-z][a-z0-9_]*\.json$/.test(f))
    .map((f) => f.slice(0, -5))
    .sort();
export function loadPDK(name: string): PDK {
  const pdk = PDKSchema.parse(
    JSON.parse(readFileSync(path.join(directory(), `${name}.json`), 'utf8')),
  );
  if (pdk.name !== name) throw new Error(`pdks/${name}.json declares PDK ${pdk.name}`);
  return pdk;
}
type Kind = keyof PDK['components'];
/** Kinds drawn as fixed cells: always placed, never routed, with no path to measure. */
export const hasFixedCell = (kind: Kind) =>
  kind === 'ideal_coupler' || kind === 'electro_optic_line';
/** The mode model of the cross-section a component kind is drawn with. */
export const componentMode = (pdk: PDK, kind: Kind) => {
  const component = pdk.components[kind];
  return component ? (pdk.cross_sections[component.cell.cross_section]?.mode ?? null) : null;
};
type Coupling = z.infer<typeof CouplingSchema>;
/** Coupling per µm and the bends' share of it at a wavelength, linear between the given ones. */
function couplingAt(c: Coupling, wavelength_um: number) {
  const after = c.wavelength_um.findIndex((w) => w >= wavelength_um);
  const k = Math.max(1, after === -1 ? c.wavelength_um.length - 1 : after);
  const t =
    (wavelength_um - c.wavelength_um[k - 1]) / (c.wavelength_um[k] - c.wavelength_um[k - 1]);
  const at = (values: number[]) => values[k - 1] + (values[k] - values[k - 1]) * t;
  return { per_um: at(c.per_um), bends: at(c.bend_length_um) };
}
/** Share of the light that crosses over along a straight section of this length. */
export function coupledShare(c: Coupling, length_um: number, wavelength_um: number) {
  const { per_um, bends } = couplingAt(c, wavelength_um);
  return Math.sin(per_um * (length_um + bends)) ** 2;
}
/** Shortest straight length, to 1 nm, that gives a share at the design wavelength. */
export function coupledLength(c: Coupling, share: number) {
  const { per_um, bends } = couplingAt(c, c.design_wavelength_um);
  return Math.round((Math.asin(Math.sqrt(share)) / per_um - bends) * 1000) / 1000;
}
/** Steady power and temperature of the heater behind a commanded phase. Heat only adds phase, so a
 * negative phase is reached by the next whole turn; null if the process has no heater model. */
export function heaterPoint(
  pdk: PDK,
  kind: keyof PDK['components'],
  phase_rad: number,
  length_um: number,
) {
  const heating = pdk.components[kind]?.heating;
  if (!heating) return null;
  const turn = 2 * Math.PI;
  const added = phase_rad < 0 ? phase_rad + turn * Math.ceil(-phase_rad / turn) : phase_rad;
  const power_mw = (added / Math.PI) * heating.half_wave_power_mw;
  // One mW per µm is 1000 W per metre.
  const rise_k = ((1000 * power_mw) / length_um) * heating.heater_rise_k_per_w_per_m;
  return { power_mw, rise_k };
}
/** Every PDK source that is not calibrated, as "where: reference". */
export function uncalibratedSources(pdk: PDK) {
  return [
    ...Object.entries(pdk.materials).flatMap(([n, m]) => [
      [`material ${n}`, m.source] as const,
      ...('static_permittivity' in m && m.static_permittivity
        ? [[`material ${n} static permittivity`, m.static_permittivity.source] as const]
        : []),
      ...('resistivity_ohm_m' in m && m.resistivity_ohm_m
        ? [[`material ${n} resistivity`, m.resistivity_ohm_m.source] as const]
        : []),
      ...('electro_optic' in m && m.electro_optic
        ? [[`material ${n} electro-optic coefficients`, m.electro_optic.source] as const]
        : []),
    ]),
    ...Object.entries(pdk.cross_sections).flatMap(([n, x]) => [
      ...(x.mode ? [[`cross-section ${n} mode`, x.mode.source] as const] : []),
      ...(x.geometry_source ? [[`cross-section ${n} geometry`, x.geometry_source] as const] : []),
      ...Object.entries(x.variation ?? {}).flatMap(([q, v]) =>
        v ? [[`cross-section ${n} ${q} variation`, v.source] as const] : [],
      ),
    ]),
    ...Object.entries(pdk.electrodes).flatMap(([n, e]) => [
      [`electrodes ${n} geometry`, e.geometry_source] as const,
      ...(e.modulation ? [[`electrodes ${n} modulation`, e.modulation.source] as const] : []),
    ]),
    ...Object.entries(pdk.components).map(([n, c]) => [`component ${n}`, c!.source] as const),
  ]
    .filter(([, source]) => !source.calibrated)
    .map(([where, source]) => `${pdk.name} ${where} (${source.kind}): ${source.reference}`);
}

const inside = (value: number, [low, high]: [number, number]) => value >= low && value <= high;

/** Each cross-section's layer, materials, rib and crystal orientation must be consistent. */
export function crossSectionProblems(pdk: PDK): string[] {
  const problems: string[] = [];
  for (const [name, x] of Object.entries(pdk.cross_sections)) {
    if (!pdk.layers[x.layer]) problems.push(`cross-section ${name} uses unknown layer ${x.layer}`);
    if ((x.slab_layer === null) !== (x.slab_width_um === null))
      problems.push(`cross-section ${name} must give its slab width and layer together`);
    else if (x.slab_layer && !pdk.layers[x.slab_layer])
      problems.push(`cross-section ${name} uses unknown layer ${x.slab_layer}`);
    if (x.width_um < pdk.rules.minimum_width_um)
      problems.push(`cross-section ${name} is narrower than the minimum width`);
    const alternative = x.variation?.core_material_alternative?.material;
    for (const material of [x.core_material, x.cladding_material, alternative])
      if (material && !pdk.materials[material])
        problems.push(`cross-section ${name} uses unknown material ${material}`);
    const uniaxial = x.core_material
      ? pdk.materials[x.core_material]?.model === 'uniaxial_sellmeier'
      : false;
    if (uniaxial !== (x.optic_axis !== null))
      problems.push(
        `cross-section ${name} must state an optic axis exactly when its core is uniaxial`,
      );
    if (x.slab_thickness_um !== null && !(x.slab_thickness_um < (x.thickness_um ?? 0)))
      problems.push(`cross-section ${name} slab must be thinner than its core`);
    if (x.slab_width_um !== null && !(x.slab_thickness_um && x.slab_width_um > x.width_um))
      problems.push(`cross-section ${name} slab must exist and be wider than its core`);
  }
  return problems;
}

/** Electrodes must modulate a known electro-optic guide that fits between them. */
export function electrodeProblems(pdk: PDK): string[] {
  const problems: string[] = [];
  for (const [name, e] of Object.entries(pdk.electrodes)) {
    if (!pdk.layers[e.layer]) problems.push(`electrodes ${name} use unknown layer ${e.layer}`);
    if (pdk.materials[e.material]?.model !== 'complex_index')
      problems.push(`electrodes ${name} need a conductor, not ${e.material}`);
    const guide = pdk.cross_sections[e.cross_section];
    if (!guide) {
      problems.push(`electrodes ${name} use unknown cross-section ${e.cross_section}`);
      continue;
    }
    const core = guide.core_material ? pdk.materials[guide.core_material] : undefined;
    if (core?.model !== 'uniaxial_sellmeier' || !core.electro_optic || !core.static_permittivity)
      problems.push(`electrodes ${name} need a core with Pockels and permittivity data`);
    if (e.height_um < (guide.thickness_um ?? 0) && guide.width_um >= e.gap_um)
      problems.push(`electrodes ${name} overlap the guide`);
    if (e.height_um < (guide.slab_thickness_um ?? 0))
      problems.push(`electrodes ${name} overlap the unetched film`);
  }
  return problems;
}

/** Instances, geometry and sweep must agree with the PDK declarations and validity ranges. */
export function pdkChecks(ir: EngineeringIR): CheckResult[] {
  const pdk = ir.technology;
  const spec = ir.specification;
  const models: string[] = [];
  const validity: string[] = [];
  const geometry: string[] = [];
  const sweep: [number, number] = [
    (spec.wavelength_nm - spec.sweep_span_nm / 2) / 1000,
    (spec.wavelength_nm + spec.sweep_span_nm / 2) / 1000,
  ];
  for (const i of ir.netlist.instances) {
    const component = pdk.components[i.kind];
    if (!component) {
      models.push(`${i.name}: ${pdk.name} has no ${i.kind}`);
      continue;
    }
    const declared = component.ports.map((p) => `${p.name}:${p.domain}`).sort();
    if (canonical(i.ports.map((p) => `${p.name}:${p.domain}`).sort()) !== canonical(declared))
      models.push(`${i.name}: ports must be ${declared.join(', ')}`);
    // Parameters each primitive model needs; their allowed values come from the PDK below.
    const shape =
      i.kind === 'ideal_coupler'
        ? i.coupling_ratio !== null && i.length_um === null && i.phase_control === null
        : i.length_um !== null &&
          i.coupling_ratio === null &&
          (i.phase_control !== null) === (i.kind === 'phase_shifter');
    if (!shape || (i.voltage_control !== null) !== (i.kind === 'electro_optic_line'))
      models.push(`${i.name}: parameters do not match the ${i.kind} model`);
    const values: Record<string, number | null | undefined> = {
      coupling_ratio: i.coupling_ratio,
      length_um: i.length_um,
      phase_rad: i.phase_control?.phase_rad,
      active_length_um: i.phase_control?.active_length_um,
      voltage_v: i.voltage_control?.voltage_v,
    };
    if (i.voltage_control) {
      const line = pdk.electrodes[i.voltage_control.electrodes];
      if (!line)
        models.push(`${i.name}: ${pdk.name} has no electrodes ${i.voltage_control.electrodes}`);
      else if (!line.modulation || !pdk.cross_sections[line.cross_section]?.mode)
        models.push(`${i.name}: ${i.voltage_control.electrodes} has no modulation or mode model`);
    }
    for (const [parameter, bounds] of Object.entries(component.validity.parameters)) {
      const value = values[parameter];
      if (typeof value === 'number' && !inside(value, bounds))
        validity.push(`${i.name}.${parameter}=${value} outside [${bounds.join(', ')}]`);
    }
    if (
      !inside(sweep[0], component.validity.wavelength_um) ||
      !inside(sweep[1], component.validity.wavelength_um)
    )
      validity.push(
        `${i.kind} is valid for ${component.validity.wavelength_um.join('–')} µm, not the ${sweep.join('–')} µm sweep`,
      );
  }
  const phase = pdk.components.phase_shifter?.validity.parameters.phase_rad;
  for (const v of spec.tuning?.variables ?? [])
    if (phase && !(inside(v.min_phase_rad, phase) && inside(v.max_phase_rad, phase)))
      validity.push(`tuning bounds of ${v.instance_path.join('/')} exceed the phase validity`);
  geometry.push(...crossSectionProblems(pdk), ...electrodeProblems(pdk));
  for (const [kind, component] of Object.entries(pdk.components)) {
    const optical = pdk.cross_sections[component!.cell.cross_section];
    if (!optical)
      geometry.push(`${kind} uses unknown cross-section ${component!.cell.cross_section}`);
    else if (kind !== 'ideal_coupler' && !optical.mode)
      geometry.push(`${kind} cross-section ${component!.cell.cross_section} has no mode model`);
    const { splitting, coupling, model, validity: valid, cell } = component!;
    if ((splitting !== null) !== (model.name === 'sampled_coupler'))
      geometry.push(`${kind} must state its splitting exactly when its model is sampled`);
    else if (
      splitting &&
      (valid.wavelength_um[0] < splitting.wavelength_um[0] ||
        valid.wavelength_um[1] > splitting.wavelength_um.at(-1)!)
    )
      geometry.push(`${kind} is declared valid beyond its simulated wavelengths`);
    if ((coupling !== null) !== (model.name === 'length_set_coupler'))
      geometry.push(`${kind} must state its coupling exactly when its length sets it`);
    else if (coupling) {
      const shares = valid.parameters.coupling_ratio;
      if (!shares || shares[0] < 0 || shares[1] > 1 || !(coupledLength(coupling, shares[0]) >= 0))
        geometry.push(`${kind} cannot be drawn for every coupling ratio it is declared valid for`);
      if (
        valid.wavelength_um[0] < coupling.wavelength_um[0] ||
        valid.wavelength_um[1] > coupling.wavelength_um.at(-1)!
      )
        geometry.push(`${kind} is declared valid beyond its simulated wavelengths`);
      if ('length' in cell.settings)
        geometry.push(`${kind} fixes the length that its coupling ratio must set`);
    }
    const actuator = component!.cell.actuator_cross_section;
    if (component!.heating && !actuator)
      geometry.push(`${kind} states a heater but no actuator cross-section`);
    if ((kind === 'phase_shifter') !== (actuator !== null))
      geometry.push(`${kind} must declare an actuator cross-section exactly when it has one`);
    else if (actuator && pdk.cross_sections[actuator]?.layer === optical?.layer)
      geometry.push(`${kind} actuator shares the optical layer`);
  }
  return [
    check(
      'component_models',
      models.length === 0,
      'Every instance kind exists in the PDK with its declared ports and the parameters its model needs.',
      { problems: models },
    ),
    check(
      'model_validity',
      validity.length === 0,
      'Sweep, instance parameters and tuning bounds lie inside each PDK model validity range.',
      { problems: validity },
    ),
    check(
      'pdk_geometry',
      geometry.length === 0,
      'PDK cross-sections, layers, materials and minimum widths are internally consistent.',
      { problems: geometry },
    ),
  ];
}
