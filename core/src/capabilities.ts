/**
 * Machine-readable capability audit. An agent reads this to see what exists, how far it goes
 * and what is missing. Every implemented or partial capability names the tests that prove it;
 * core/tests/capabilities.test.ts fails if a named test does not exist, and the generated table
 * is generated from this list.
 */
import { listPDKs } from './pdk.js';

export type CapabilityStatus = 'implemented' | 'partial' | 'missing';
export interface Capability {
  domain: string;
  name: string;
  status: CapabilityStatus;
  /** Exact TypeScript test titles, or `tests/<file>.py::<function>` for Python tests. */
  evidence: string[];
  limitation: string;
}

export const CAPABILITIES: Capability[] = [
  {
    domain: 'contracts',
    name: 'typed_shared_contracts',
    status: 'implemented',
    evidence: [
      'tests/test_generated_contracts.py::test_python_models_are_generated_from_ts_contract',
      'OpenAPI local schema references resolve',
    ],
    limitation: 'Pre-1.0 contract; version 3.0 artifacts are not migrated from earlier versions.',
  },
  {
    domain: 'design',
    name: 'designs_are_data',
    status: 'implemented',
    evidence: [
      'engine sources never name a device family, device instance or device port',
      'checked-in design files equal their generators and compile without engine changes',
      'cascades of up to four stages simulate without new engine code',
    ],
    limitation: 'Four primitive kinds: coupler, waveguide, phase shifter and electro-optic line.',
  },
  {
    domain: 'design',
    name: 'hierarchical_netlists',
    status: 'implemented',
    evidence: [
      'two reused modules flatten to distinct primitives with traceable aliases',
      'a hierarchical design flattens with source paths and keeps its module definitions',
    ],
    limitation: 'At most 32 levels and 10000 expanded primitives.',
  },
  {
    domain: 'design',
    name: 'semantic_validation',
    status: 'implemented',
    evidence: [
      'canonical compilation has stable IDs and native Component/Port/PDK contracts',
      'layout plan rejects a route whose end is not a placed instance',
    ],
    limitation: 'Schema-valid but physically meaningless parameter combinations can still pass.',
  },
  {
    domain: 'pdk',
    name: 'pdk_as_data_with_sources',
    status: 'implemented',
    evidence: [
      'the PDK is loaded from data, binds the design identity and rejects unknown names',
      'tests/test_pdk.py::test_a_cell_that_disagrees_with_its_declared_ports_is_a_pdk_error',
      'tests/test_pdk.py::test_simulation_uses_the_pdk_mode_model',
      'the modulator layout completes and its light follows the voltage',
    ],
    limitation:
      'A demonstration SiN PDK, and 400 nm thin-film LN and 300 nm thin-film LT PDKs assembled from the public Luxtelligence stacks; no foundry-issued PDK.',
  },
  {
    domain: 'pdk',
    name: 'anisotropic_electro_optic_materials',
    status: 'partial',
    evidence: [
      'a uniaxial core states its optic axis, its Pockels data and a rib thinner than its core',
      'tests/test_electro_optic.py::test_the_lithium_niobate_pdk_states_principal_indices_and_refuses_isotropic_use',
    ],
    limitation:
      'Uniaxial Sellmeier indices, clamped permittivity and Pockels coefficients, rib cross-sections, optic-axis orientation and electrodes are sourced PDK data (x-cut thin-film LN and LT on the public Luxtelligence stacks); used by rib and modulator characterization for one crystal orientation only.',
  },
  {
    domain: 'physics',
    name: 'electro_optic_actuation',
    status: 'partial',
    evidence: [
      'electrodes need a conductor, a known electro-optic guide and clearance from it',
      'tests/test_electro_optic.py::test_field_solver_reproduces_the_conformal_map_capacitance',
      'tests/test_electro_optic.py::test_mode_overlap_matches_modes_solved_again_and_the_recorded_result',
      'tests/test_electro_optic.py::test_line_agrees_with_the_foundry_measurement_reported_at_65_ghz',
      'tests/test_electro_optic.py::test_modulation_models_are_accepted_evidence_for_the_current_pdk',
      'tests/test_electro_optic.py::test_lithium_tantalate_model_reproduces_a_published_modulator',
      'the modulator layout completes and its light follows the voltage',
      'tests/test_line_layout.py::test_damaged_lines_fail_the_geometry_checks',
      'tests/test_optimize_line.py::test_rejected_candidates_are_recorded_and_never_simulated',
      'tests/test_frequency_response.py::test_mismatched_ends_agree_with_direct_integration_of_the_standing_wave',
    ],
    limitation:
      'Push-pull coplanar lines on x-cut film: steady voltage to phase and electrode absorption in circuits, output against voltage in every run, with pads and tapers in the layout. A separate analysis gives the frequency response with pads, tapers and terminations, and a search finds electrodes for a bandwidth, reflection and loss goal; the circuit S-matrix itself is steady-state, and dielectric loss, probes and periodic electrodes are not modelled.',
  },
  {
    domain: 'pdk',
    name: 'foundry_pdk',
    status: 'missing',
    evidence: [],
    limitation:
      'No foundry PDK or rule deck; cspdk and ubcpdk ship only placeholder compact models.',
  },
  {
    domain: 'simulation',
    name: 's_parameter_circuit_solver',
    status: 'implemented',
    evidence: [
      'design → TS IR → semantic validation → JSON → Python SAX → result',
      'a phase shifter keeps its electrical terminals outside the optical matrix',
      'tests/test_pdk.py::test_simulation_uses_the_pdk_mode_model',
    ],
    limitation:
      'SAX frequency domain only; reciprocal compact models; couplers use simulated powers where the PDK has them and are ideal otherwise, and propagation loss is uniform.',
  },
  {
    domain: 'simulation',
    name: 'independent_network_reference',
    status: 'implemented',
    evidence: ['independent verification rejects corrupted phase, gain, dimensions and port order'],
    limitation:
      'Shares the compact-model equations with SAX: it checks the solver, not the physics.',
  },
  {
    domain: 'simulation',
    name: 'spectral_sampling_and_resonances',
    status: 'implemented',
    evidence: [
      'an undersampled spectrum fails although every sampled S-parameter is correct',
      'a clipped window fails the declared resonance measurement',
      'narrow weakly coupled resonances need, and pass with, an explicitly refined grid',
    ],
    limitation: 'Resonance measurement finds peaks only, at half of the peak power.',
  },
  {
    domain: 'simulation',
    name: 'loss_bend_and_dispersion_models',
    status: 'missing',
    evidence: [],
    limitation:
      'Only a uniform propagation loss stated by the PDK; no bend loss, and bends carry straight-guide phase; linear dispersion.',
  },
  {
    domain: 'simulation',
    name: 'time_domain_circuit',
    status: 'missing',
    evidence: [],
    limitation: 'No transient or modulated-signal circuit simulation.',
  },
  {
    domain: 'physics',
    name: 'cross_section_mode_characterization',
    status: 'partial',
    evidence: [
      'tests/test_characterization.py::test_fdtdx_reproduces_the_analytic_slab_within_the_validation_criterion',
      'tests/test_characterization.py::test_strip_mode_model_is_the_accepted_characterization_evidence',
      'tests/test_characterization.py::test_verification_accepts_matching_evidence_and_rejects_tampering',
      'the modulator layout completes and its light follows the voltage',
      'engine code reaches FDTDX only through time stepping, never its tidy3d-backed mode features',
    ],
    limitation:
      'The SiN strip is characterized by FDTDX with exact cell fill fractions; lithium niobate and tantalate ribs with sloped sidewalls use a local FDE solver checked against it. No bends and no roughness.',
  },
  {
    domain: 'physics',
    name: 'device_level_em_characterization',
    status: 'partial',
    evidence: [
      'tests/test_pdk.py::test_simulated_splitting_must_match_its_evidence',
      'tests/test_pdk.py::test_the_coupling_law_must_reproduce_its_simulations',
      'tests/test_pdk.py::test_a_coupler_is_drawn_and_simulated_at_the_length_its_ratio_needs',
      'tests/test_pdk.py::test_a_sampled_coupler_carries_its_simulated_loss_through_the_circuit',
    ],
    limitation:
      'The demonstration process has a coupler whose length is set by the ratio asked for (four lengths, five wavelengths, two grids); lithium tantalate has one fixed 2x2 coupler. Reflection and phase error are not simulated, and lithium niobate couplers are ideal.',
  },
  {
    domain: 'physics',
    name: 'planar_mode_experiment_loop',
    status: 'implemented',
    evidence: [
      'straight waveguide autonomous evidence loop accepts valid physics',
      'false LLM explanation cannot override numerical evidence',
      'missing capability yields an actionable development DAG, never fake execution',
    ],
    limitation: 'Symmetric planar TE slab only.',
  },
  {
    domain: 'physics',
    name: 'electrothermal_actuation',
    status: 'partial',
    evidence: [
      'heater power follows the phase, only ever adds it, and is unknown without a model',
      'tests/test_thermal.py::test_a_wide_heater_conducts_straight_down',
      'tests/test_thermal.py::test_stored_heater_evidence_must_match_the_process',
      'tests/test_thermal.py::test_the_stored_heater_power_is_what_the_solvers_give',
    ],
    limitation:
      'Steady power and heater temperature of one assumed heater stack in the demonstration process, by 2D heat conduction and mode overlap. The phase is still what a design states; voltage, speed, crosstalk between heaters and air trenches are not modelled.',
  },
  {
    domain: 'devices',
    name: 'lasers',
    status: 'missing',
    evidence: [],
    limitation: 'No gain or laser model.',
  },
  {
    domain: 'devices',
    name: 'detectors',
    status: 'missing',
    evidence: [],
    limitation: 'No absorption or photocurrent model.',
  },
  {
    domain: 'devices',
    name: 'wavelength_multiplexers',
    status: 'partial',
    evidence: ['a two-channel multiplexer sends each wavelength to its own output'],
    limitation:
      'Two channels by one unbalanced interferometer, or four evenly spaced ones by three (challenges/four_wavelengths_made), in the demonstration process; heaters must be set after fabrication; narrow, rounded channels. No arrayed-waveguide gratings and no flat-top channels.',
  },
  {
    domain: 'devices',
    name: 'polarization_devices',
    status: 'missing',
    evidence: [],
    limitation: 'TE light only; no rotators, splitters or TM circuits.',
  },
  {
    domain: 'layout',
    name: 'placement',
    status: 'partial',
    evidence: [
      'anchored placement keeps sub-nanometre link requests within the 1 nm layout grid',
      'negative, zero and large imbalances route in a four-stage series layout',
    ],
    limitation: 'Placement is declared (absolute or port-anchored); no automatic placer.',
  },
  {
    domain: 'layout',
    name: 'routing',
    status: 'implemented',
    evidence: [
      'a route without steps is found by the automatic router and backannotated',
      'bundled routes keep their separation and pass spacing, LVS and crossing checks',
      'the layout engine rejects routes that cannot be drawn with the PDK bend radius',
    ],
    limitation:
      'Manhattan routes with circular bends; no waveguide crossings, and no tapers outside the electro-optic line cell.',
  },
  {
    domain: 'layout',
    name: 'layout_versus_schematic',
    status: 'implemented',
    evidence: [
      'independent LVS reports opens, shorts and pins without geometry',
      'a crossing waveguide fails even though pin connectivity cannot see it',
      'tests/test_lvs.py::test_three_pins_at_one_point_are_ambiguous_and_domains_never_mix',
    ],
    limitation: 'Pin-based extraction with geometric evidence, not polygon device recognition.',
  },
  {
    domain: 'layout',
    name: 'design_rule_checks',
    status: 'partial',
    evidence: [
      'corrupt extraction, geometry, lengths, links and removed GDS segments cannot pass',
      'verification rejects moved/missing metal, swapped terminals, altered phase and controls',
    ],
    limitation: 'Demonstration width, spacing and bend-radius rules; no foundry rule deck.',
  },
  {
    domain: 'layout',
    name: 'length_backannotation',
    status: 'implemented',
    evidence: [
      'arm imbalance and link lengths are measured from the routed geometry',
      'violated layout constraints fail verification with measured evidence',
    ],
    limitation: 'Lengths only; bends are not given separate phase or loss.',
  },
  {
    domain: 'optimization',
    name: 'phase_target_tuning',
    status: 'implemented',
    evidence: [
      'full target design uses measured lengths and preserves exact optical and metal polygons',
      'hard budget failure retains best candidate, GDS, final simulation and independent failed report',
      'tests/test_tuning.py::test_budget_counts_actual_sax_calls_including_jacobian',
    ],
    limitation:
      'Bounded local search over at most four phases; no global optimality or feasibility proof.',
  },
  {
    domain: 'optimization',
    name: 'geometry_inverse_design',
    status: 'partial',
    evidence: [
      'a shape goal must be complete and consistent before anything is searched',
      'tests/test_optimize_shape.py::test_gaps_too_narrow_to_make_are_filled_before_simulation',
      'a mirrored shape is drawn on both sides and keeps clear of itself',
      'tests/test_optimize_shape.py::test_a_published_1x2_design_splits_the_light_evenly',
      'shape candidates are resolved to numbers or rejected with reasons',
      'each fault measured on the file fails its own check',
      'a stored search becomes a layout and a report that says the goal was missed',
      'tests/test_shape_layout.py::test_the_file_is_the_simulated_shape_with_its_ports',
      'tests/test_optimize_shape.py::test_the_shape_search_improves_on_its_start_and_never_simulates_a_rejected_shape',
      'tests/test_optimize_shape.py::test_fdtdx_passes_a_straight_guide_and_loses_light_at_a_gap',
    ],
    limitation:
      'Local search over a few widths and positions with 3D FDTDX; east-facing outputs only, vertical walls, no slab, about 0.02 dB accuracy. The layout belongs to no foundry process and results do not enter a PDK. No adjoint gradients.',
  },
  {
    domain: 'verification',
    name: 'evidence_provenance_and_integrity',
    status: 'implemented',
    evidence: [
      'same input reproduces GDS and circuit JSON across isolated backend processes',
      'corrupted simulation, topology, GDS and inventory cannot pass verification',
      'trace, target, fixed-state and selected-control corruption fail without relying on artifact hashes',
    ],
    limitation: 'Local SHA-256 inventory; not a signed attestation.',
  },
  {
    domain: 'optimization',
    name: 'fibre_coupling',
    status: 'partial',
    evidence: [
      'the chosen tip is the one that survives the width error, not the best on paper',
      'a scan that is incomplete, unguided or not converged is refused',
      'tests/test_fibre_tip.py::test_overlap_of_two_gaussians_matches_the_formula',
    ],
    limitation:
      'Width of the tip at the chip edge only, by mode overlap with a Gaussian beam. No facet reflection, no taper, no misalignment and no layout.',
  },
  {
    domain: 'verification',
    name: 'variability_and_yield',
    status: 'missing',
    evidence: [],
    limitation:
      'No automatic process variation, corners, Monte Carlo or yield; one offline sweep of rib angle, etch depth and width is recorded in docs/eom-designs.md.',
  },
  {
    domain: 'verification',
    name: 'measured_reference_comparison',
    status: 'missing',
    evidence: [],
    limitation: 'No measured reference data in the repository.',
  },
  {
    domain: 'verification',
    name: 'measurement_validation_and_signoff',
    status: 'missing',
    evidence: [],
    limitation:
      'Designs are not validated against measurements of themselves, and there is no foundry signoff.',
  },
  {
    domain: 'integration',
    name: 'http_mcp_cli',
    status: 'implemented',
    evidence: [
      'real HTTP API reuses TS compiler and completes design',
      'real MCP stdio tools use TS contract and retrieve binary GDS',
    ],
    limitation: 'Trusted-local service without authentication or multi-tenant isolation.',
  },
  {
    domain: 'integration',
    name: 'long_running_jobs',
    status: 'missing',
    evidence: [],
    limitation: 'Requests are synchronous; FDTDX characterization runs only as an offline command.',
  },
];

export const missingCapabilities = () => CAPABILITIES.filter((c) => c.status === 'missing');
/** What GET /v1/capabilities, MCP get_capabilities and `agentpic capabilities` return. */
export const capabilityReport = () => ({
  schema_version: '3.0',
  core: 'typescript',
  solvers: { circuit: 'sax', electromagnetic: 'fdtdx (optional em dependency group)' },
  primitives: ['ideal_coupler', 'waveguide', 'phase_shifter', 'electro_optic_line'],
  pdks: listPDKs(),
  capabilities: CAPABILITIES,
  missing: missingCapabilities().map((c) => c.name),
});
const mark = { implemented: '✅ implemented', partial: '🟡 partial', missing: '❌ missing' };
/** The capability table, regenerated by `pnpm run generate`. */
export const capabilityTable = () =>
  [
    '| Domain | Capability | Status | Limitation |',
    '|---|---|---|---|',
    ...CAPABILITIES.map(
      (c) => `| ${c.domain} | \`${c.name}\` | ${mark[c.status]} | ${c.limitation} |`,
    ),
  ].join('\n');
export const TABLE_START = '<!-- capabilities:start (generated by pnpm run generate) -->';
export const TABLE_END = '<!-- capabilities:end -->';
