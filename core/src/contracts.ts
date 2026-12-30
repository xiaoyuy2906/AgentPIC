/** Sole editable contract source. Python models are generated from its JSON Schema. */
import { z } from 'zod';
import { PhysicsContracts } from './physics/contracts.js';
const name = z.string().regex(/^[A-Za-z][A-Za-z0-9_]*$/);
// Hierarchical instance path such as "module/instance"; a flat instance is its own path.
const instancePath = z.string().regex(/^[A-Za-z][A-Za-z0-9_]*(\/[A-Za-z][A-Za-z0-9_]*)*$/);
const positive = () => z.number().positive();
const pdkName = z.string().regex(/^[a-z][a-z0-9_]*$/);
const record = <T extends z.ZodType>(value: T) => z.record(z.string(), value);
const phase = () =>
  z
    .number()
    .min(-4 * Math.PI)
    .max(4 * Math.PI);
export const TuningSpecSchema = z
  .strictObject({
    targets: z
      .array(
        z.strictObject({
          input_port: name,
          output_port: name,
          wavelength_nm: z.number().min(1450).max(1650),
          power: z.number().min(0).max(1),
        }),
      )
      .min(1)
      .max(16),
    variables: z
      .array(
        z.strictObject({
          instance_path: z.array(name).min(1),
          min_phase_rad: phase(),
          max_phase_rad: phase(),
        }),
      )
      .min(1)
      .max(4),
    // Couplers drift with wavelength, so targets at several wavelengths need a coarser one.
    power_tolerance: z.number().min(1e-9).max(0.1).default(1e-6),
    max_evaluations: z.number().int().min(1).max(512).default(128),
  })
  .meta({ id: 'TuningSpec' });
export const ResolvedTuningVariableSchema = z
  .strictObject({
    instance: name,
    min_phase_rad: phase(),
    max_phase_rad: phase(),
  })
  .meta({ id: 'ResolvedTuningVariable' });
export const TuningCandidateSchema = z
  .strictObject({
    controls: record(phase()),
    powers: z.array(z.number().nonnegative()),
  })
  .meta({ id: 'TuningCandidate' });
export const TuningResultSchema = z
  .strictObject({
    backend: z.string().min(1),
    status: z.enum(['target_met', 'target_not_met', 'budget_exhausted']),
    controls: record(phase()),
    predicted_powers: z.array(z.number().nonnegative()),
    maximum_error: z.number().nonnegative(),
    evaluations: z.number().int().min(1).max(512),
    evaluation_trace: z.array(TuningCandidateSchema).min(1).max(512),
    termination_reason: z.string(),
  })
  .meta({ id: 'TuningResult' });
export const PhaseControlSchema = z
  .strictObject({
    phase_rad: z
      .number()
      .min(-4 * Math.PI)
      .max(4 * Math.PI),
    active_length_um: positive().default(100),
  })
  .meta({ id: 'PhaseControl' });
// Push-pull drive of two guides in the opposite gaps of one coplanar line.
export const VoltageControlSchema = z
  .strictObject({
    // Steady voltage on the signal conductor; the grounds are at zero.
    voltage_v: z.number(),
    // The PDK electrodes that form the line.
    electrodes: name,
  })
  .meta({ id: 'VoltageControl' });
export const PortSchema = z
  .strictObject({
    name,
    domain: z.enum(['optical', 'electrical']).default('optical'),
    direction: z.enum(['input', 'output', 'bidirectional']).default('bidirectional'),
  })
  .meta({ id: 'Port' });
export const ComponentSchema = z
  .strictObject({
    name,
    kind: z.enum(['ideal_coupler', 'waveguide', 'phase_shifter', 'electro_optic_line']),
    ports: z.array(PortSchema).min(1),
    length_um: positive().nullable().default(null),
    coupling_ratio: z.number().min(0).max(1).nullable().default(null),
    phase_control: PhaseControlSchema.nullable().default(null),
    voltage_control: VoltageControlSchema.nullable().default(null),
  })
  .meta({ id: 'Component' });
export const EndpointSchema = z
  .strictObject({ instance: name, port: name })
  .meta({ id: 'Endpoint' });
export const ConnectionSchema = z
  .strictObject({ a: EndpointSchema, b: EndpointSchema })
  .meta({ id: 'Connection' });
export const CircuitSchema = z
  .strictObject({
    instances: z.array(ComponentSchema).min(1),
    connections: z.array(ConnectionSchema),
    ports: record(EndpointSchema),
  })
  .meta({ id: 'Circuit' });
export const ModuleInstanceSchema = z
  .strictObject({ name, definition: name })
  .meta({ id: 'ModuleInstance' });
export const CircuitDefinitionSchema = z
  .strictObject({
    name,
    primitives: z.array(ComponentSchema).max(256),
    modules: z.array(ModuleInstanceSchema).max(256),
    connections: z.array(ConnectionSchema),
    ports: z.record(name, EndpointSchema),
  })
  .meta({ id: 'CircuitDefinition' });
export const CircuitHierarchySchema = z
  .strictObject({
    schema_version: z.literal('1.0').default('1.0'),
    top: name,
    definitions: z.array(CircuitDefinitionSchema).min(1).max(256),
  })
  .meta({ id: 'CircuitHierarchy' });
export const FlattenedCircuitSchema = z
  .strictObject({
    schema_version: z.literal('1.0'),
    top: name,
    circuit: CircuitSchema,
    instance_paths: record(z.array(name).min(1)),
  })
  .meta({ id: 'FlattenedCircuit' });
export const PlacementSchema = z
  .strictObject({
    x_um: z.number().default(0),
    y_um: z.number().default(0),
    rotation_deg: z.union([z.literal(0), z.literal(90), z.literal(180), z.literal(270)]).default(0),
    // With an anchor, (x_um, y_um) offsets this instance's `port` from the anchor port.
    anchor: z.strictObject({ instance: instancePath, port: name }).nullable().default(null),
    port: name.nullable().default(null),
  })
  .meta({ id: 'Placement' });
export const RouteStepSchema = z
  .union([
    z.strictObject({ dx_um: z.number() }),
    z.strictObject({ dy_um: z.number() }),
    z.strictObject({ x_um: z.number() }),
    z.strictObject({ y_um: z.number() }),
    z.strictObject({ x_from_end_um: z.number() }),
    z.strictObject({ y_from_end_um: z.number() }),
  ])
  .meta({ id: 'RouteStep' });
// Without steps, GDSFactory's Manhattan router chooses the path between the two ports.
export const RouteSchema = z
  .strictObject({ steps: z.array(RouteStepSchema).max(16).default([]) })
  .meta({ id: 'Route' });
export const BundleSchema = z
  .strictObject({
    routes: z.array(instancePath).min(2).max(32),
    separation_um: positive().default(5),
  })
  .meta({ id: 'Bundle' });
export const LayoutConstraintSchema = z
  .discriminatedUnion('kind', [
    z.strictObject({
      kind: z.literal('length'),
      instance: instancePath,
      value_um: positive(),
      tolerance_um: positive().default(0.001),
    }),
    z.strictObject({
      kind: z.literal('length_difference'),
      a: instancePath,
      b: instancePath,
      value_um: z.number(),
      tolerance_um: positive().default(0.002),
    }),
  ])
  .meta({ id: 'LayoutConstraint' });
export const LayoutPlanSchema = z
  .strictObject({
    placements: z.record(instancePath, PlacementSchema),
    routes: z.record(instancePath, RouteSchema).default({}),
    // Bundled routes are routed together with a common edge-to-edge separation.
    bundles: z.array(BundleSchema).max(16).default([]),
    constraints: z.array(LayoutConstraintSchema).max(64).default([]),
  })
  .meta({ id: 'LayoutPlan' });
export const MeasurementSchema = z
  .strictObject({
    kind: z.literal('resonances'),
    input_port: name,
    output_port: name,
    min_count: z.number().int().min(1).max(64).default(2),
  })
  .meta({ id: 'Measurement' });
export const DesignSpecSchema = z
  .strictObject({
    schema_version: z.literal('3.0').default('3.0'),
    name,
    // A PDK data file in pdks/; its components, models and validity ranges bind the design.
    pdk: pdkName.default('sin_demo_v1'),
    circuit: z.union([CircuitSchema, CircuitHierarchySchema]),
    port_order: z.array(name).min(1).max(64),
    wavelength_nm: z.number().min(1500).max(1600).default(1550),
    sweep_span_nm: z.number().positive().max(100).default(40),
    sweep_points: z.number().int().min(3).max(10001).default(201),
    outputs: z
      .array(z.enum(['netlist', 'simulation', 'gds', 'verification']))
      .min(1)
      .default(['netlist', 'simulation', 'gds', 'verification']),
    layout: LayoutPlanSchema.nullable().default(null),
    tuning: TuningSpecSchema.nullable().default(null),
    measurements: z.array(MeasurementSchema).max(16).default([]),
  })
  .meta({ id: 'DesignSpec' });
const range = () => z.tuple([z.number(), z.number()]);
export const SourceSchema = z
  .strictObject({
    kind: z.enum(['assumption', 'literature', 'characterization', 'measurement', 'foundry']),
    reference: z.string().min(1),
    calibrated: z.boolean(),
    // Repository path of the evidence behind a characterized or measured value.
    evidence: z.string().nullable().default(null),
  })
  .meta({ id: 'Source' });
// n² = 1 + Σ b λ² / (λ² − c²), with λ and c in µm.
const sellmeierTerms = z
  .array(z.strictObject({ b: z.number(), c_um: z.number().nonnegative() }))
  .min(1)
  .max(6);
// Piezoelectric crystals differ below their acoustic resonances (unclamped, constant stress)
// and above them (clamped, constant strain); a value states which one it is.
const elasticCondition = z.enum(['clamped', 'unclamped']);
export const ElectroOpticSchema = z
  .strictObject({
    // Pockels coefficients of a 3m crystal in its own axes (z the optic axis), in pm/V.
    r13_pm_per_v: z.number(),
    r22_pm_per_v: z.number(),
    r33_pm_per_v: z.number(),
    r51_pm_per_v: z.number(),
    condition: elasticCondition,
    source: SourceSchema,
  })
  .meta({ id: 'ElectroOptic' });
export const ThermalSchema = z
  .strictObject({
    conductivity_w_per_m_k: positive(),
    // Change of refractive index per kelvin.
    index_per_k: z.number(),
    source: SourceSchema,
  })
  .meta({ id: 'Thermal' });
export const MaterialSchema = z
  .discriminatedUnion('model', [
    z.strictObject({
      model: z.literal('sellmeier'),
      terms: sellmeierTerms,
      validity_wavelength_um: range(),
      // Relative permittivity well below optical frequencies, for electrostatics.
      static_permittivity: z
        .strictObject({ value: positive(), source: SourceSchema })
        .nullable()
        .default(null),
      thermal: ThermalSchema.nullable().default(null),
      source: SourceSchema,
    }),
    z.strictObject({
      // A uniaxial crystal: ordinary index along its x and y axes, extraordinary along z.
      model: z.literal('uniaxial_sellmeier'),
      ordinary_terms: sellmeierTerms,
      extraordinary_terms: sellmeierTerms,
      validity_wavelength_um: range(),
      static_permittivity: z
        .strictObject({
          ordinary: positive(),
          extraordinary: positive(),
          condition: elasticCondition,
          source: SourceSchema,
        })
        .nullable()
        .default(null),
      electro_optic: ElectroOpticSchema.nullable().default(null),
      source: SourceSchema,
    }),
    z.strictObject({
      // An absorbing conductor at one wavelength: refractive index n + ik.
      model: z.literal('complex_index'),
      n: positive(),
      k: positive(),
      validity_wavelength_um: range(),
      // Direct-current resistivity, for microwave conductor loss.
      resistivity_ohm_m: z
        .strictObject({ value: positive(), source: SourceSchema })
        .nullable()
        .default(null),
      source: SourceSchema,
    }),
  ])
  .meta({ id: 'Material' });
export const ModeModelSchema = z
  .strictObject({
    reference_wavelength_um: positive(),
    effective_index: positive(),
    group_index: positive(),
    loss_db_per_cm: z.number().nonnegative(),
    source: SourceSchema,
  })
  .meta({ id: 'ModeModel' });
export const VariationSchema = z
  .strictObject({
    // One standard deviation of the quantity across fabricated devices.
    standard_deviation: positive(),
    source: SourceSchema,
  })
  .meta({ id: 'Variation' });
export const CrossSectionVariationSchema = z
  .strictObject({
    width_um: VariationSchema.nullable().default(null),
    thickness_um: VariationSchema.nullable().default(null),
    slab_thickness_um: VariationSchema.nullable().default(null),
    sidewall_angle_deg: VariationSchema.nullable().default(null),
    // An offset of the cladding index from its Sellmeier value at every wavelength.
    cladding_index: VariationSchema.nullable().default(null),
    // Another published model of the core material; half the difference it makes is taken as
    // one standard deviation.
    core_material_alternative: z
      .strictObject({ material: name, source: SourceSchema })
      .nullable()
      .default(null),
  })
  .meta({ id: 'CrossSectionVariation' });
export const CrossSectionSchema = z
  .strictObject({
    layer: name,
    // The core's drawn layout width, which is its width at the height drawn_width_at names.
    width_um: positive(),
    // Where on the etched sidewall the drawn width lies; the etched sidewall runs from the slab
    // top (or the core bottom without a slab) to the core top.
    drawn_width_at: z.enum(['mid_height', 'top', 'bottom']).default('mid_height'),
    // Full core height; for a rib, the unetched film beside it is slab_thickness_um thick.
    thickness_um: positive().nullable().default(null),
    slab_thickness_um: positive().nullable().default(null),
    // Full width of the unetched film, beyond which it is removed; null if it is unbounded.
    slab_width_um: positive().nullable().default(null),
    // Drawn layer of the unetched film.
    slab_layer: name.nullable().default(null),
    // Angle between sidewall and substrate; below 90 the core narrows upward.
    sidewall_angle_deg: z.number().gt(0).lt(180).default(90),
    core_material: name.nullable().default(null),
    cladding_material: name.nullable().default(null),
    // For a uniaxial core, the crystal optic axis in the cross-section's frame: in plane and
    // across the guide (x-cut, guide along crystal y), vertical (z-cut), or along the guide.
    optic_axis: z.enum(['transverse', 'vertical', 'propagation']).nullable().default(null),
    mode: ModeModelSchema.nullable().default(null),
    // Where the nominal width, thickness and sidewall angle come from.
    geometry_source: SourceSchema.nullable().default(null),
    // How the process varies around the nominal cross-section, for uncertainty budgets.
    variation: CrossSectionVariationSchema.nullable().default(null),
  })
  .meta({ id: 'CrossSection' });
export const ModulationModelSchema = z
  .strictObject({
    reference_wavelength_um: positive(),
    // Voltage-length product for a phase of pi in one guide with the full voltage across one gap.
    // Two guides in opposite gaps of one line (push-pull) need half of it.
    single_arm_vpi_length_v_cm: positive(),
    // Quasi-static line constants of the lossless electrodes.
    microwave_index: positive(),
    impedance_ohm: positive(),
    // Light absorbed by the electrodes, on top of the propagation loss of the bare guide.
    metal_loss_db_per_cm: z.number().nonnegative(),
    source: SourceSchema,
  })
  .meta({ id: 'ModulationModel' });
export const ElectrodesSchema = z
  .strictObject({
    // A ground-signal-ground line with one guide of `cross_section` centred in each gap.
    cross_section: name,
    layer: name,
    material: name,
    signal_width_um: positive(),
    ground_width_um: positive(),
    gap_um: positive(),
    // Height of the metal's lower face above the lower face of the guide's film.
    height_um: z.number().nonnegative(),
    thickness_um: positive(),
    // Cladding above the lower face of the film, and the lower cladding down to the substrate.
    upper_cladding_um: positive(),
    lower_cladding_um: positive(),
    substrate_permittivity: positive(),
    geometry_source: SourceSchema,
    modulation: ModulationModelSchema.nullable().default(null),
  })
  .meta({ id: 'Electrodes' });
/** Simulated power of a fixed two-by-two coupler; linear between the wavelengths. */
export const SplittingSchema = z
  .strictObject({
    wavelength_um: z.array(positive()).min(2),
    // To the output on the same side of the axis, and to the one across it.
    bar: z.array(z.number().min(0).max(1)),
    cross: z.array(z.number().min(0).max(1)),
  })
  .refine(
    (s) => s.bar.length === s.wavelength_um.length && s.cross.length === s.wavelength_um.length,
    'needs one bar and one cross power per wavelength',
  )
  .refine((s) => s.wavelength_um.every((w, i) => !i || w > s.wavelength_um[i - 1]), 'must ascend')
  .refine((s) => s.bar.every((b, i) => b + s.cross[i] <= 1), 'must not exceed the input power')
  .meta({ id: 'Splitting' });
/**
 * Two guides side by side: the share of the light that crosses over is
 * sin²(per_um · (length + bend_length_um)), linear in both between the wavelengths. The engine
 * draws the straight length that gives an instance's coupling_ratio at the design wavelength.
 */
export const CouplingSchema = z
  .strictObject({
    design_wavelength_um: positive(),
    wavelength_um: z.array(positive()).min(2),
    per_um: z.array(positive()),
    // The straight length that would couple as much as the two bends do.
    bend_length_um: z.array(z.number().nonnegative()),
    // Path along one guide through both bends, without the straight section.
    access_path_um: positive(),
  })
  .refine(
    (c) =>
      c.per_um.length === c.wavelength_um.length &&
      c.bend_length_um.length === c.wavelength_um.length,
    'needs one strength and one bend length per wavelength',
  )
  .refine((c) => c.wavelength_um.every((w, i) => !i || w > c.wavelength_um[i - 1]), 'must ascend')
  .refine(
    (c) =>
      c.design_wavelength_um >= c.wavelength_um[0] &&
      c.design_wavelength_um <= c.wavelength_um.at(-1)!,
    'must be designed inside its wavelengths',
  )
  .meta({ id: 'Coupling' });
/** A heater above the guide: its stack, and the power and temperature that follow from it. */
export const HeatingSchema = z
  .strictObject({
    // From the top of the core to the heater.
    gap_um: positive(),
    thickness_um: positive(),
    lower_cladding_um: positive(),
    substrate_conductivity_w_per_m_k: positive(),
    reference_wavelength_um: positive(),
    // Steady power for a phase of pi, whatever the heater's length.
    half_wave_power_mw: positive(),
    // Temperature rise of the heater for one watt per metre of its length.
    heater_rise_k_per_w_per_m: positive(),
    source: SourceSchema,
  })
  .meta({ id: 'Heating' });
export const PDKComponentSchema = z
  .strictObject({
    // Fixed cells declare local port positions; path-extruded cells have none.
    ports: z
      .array(
        z.strictObject({
          name,
          domain: z.enum(['optical', 'electrical']),
          position_um: z.tuple([z.number(), z.number()]).nullable().default(null),
          orientation_deg: z.number().nullable().default(null),
        }),
      )
      .min(1),
    cell: z.strictObject({
      // A GDSFactory component name, "extrusion" for a path along the cross-section, or
      // "push_pull_line" for the engine's own cell of two guides between coplanar electrodes.
      factory: z.string().min(1),
      cross_section: name,
      settings: record(z.number()).default({}),
      actuator_cross_section: name.nullable().default(null),
    }),
    model: z.strictObject({ name: z.string().min(1), version: z.string().min(1) }),
    // Only for the sampled_coupler model.
    splitting: SplittingSchema.nullable().default(null),
    // Only for the length_set_coupler model; the engine adds the cell's `length` setting.
    coupling: CouplingSchema.nullable().default(null),
    // Only for a component with an actuator cross-section.
    heating: HeatingSchema.nullable().default(null),
    validity: z.strictObject({
      wavelength_um: range(),
      parameters: record(range()).default({}),
    }),
    source: SourceSchema,
  })
  .meta({ id: 'PDKComponent' });
const orderedSpan = () =>
  z.tuple([positive(), positive()]).refine(([a, b]) => a < b, 'must be ordered');
/** What a search over the electrodes of one voltage-driven line may change and must reach. */
export const LineGoalSchema = z
  .strictObject({
    name,
    // The design whose line is replaced; its PDK, guide and pads stay as they are.
    design: DesignSpecSchema,
    signal_width_um: orderedSpan(),
    gap_um: orderedSpan(),
    length_um: orderedSpan(),
    minimum_metal_to_guide_um: positive(),
    minimum_bandwidth_ghz: positive(),
    // Light lost in the guides and electrodes of the uniform line.
    maximum_line_loss_db: positive(),
    // Electrical reflection at the source, from 1 GHz up to the bandwidth.
    maximum_reflection_db: z.number().negative(),
    source_ohm: positive().default(50),
    load_ohm: positive().default(50),
    max_evaluations: z.number().int().min(1).max(200).default(60),
  })
  .meta({ id: 'LineGoal' });
export const LineCandidateSchema = z
  .strictObject({ signal_width_um: positive(), gap_um: positive() })
  .meta({ id: 'LineCandidate' });
/** Light from a fibre into the narrowed slab of a rib guide at the edge of the chip. */
export const FibreTipGoalSchema = z
  .strictObject({
    name,
    pdk: pdkName,
    // The rib guide whose slab forms the tip.
    cross_section: name,
    wavelength_um: positive(),
    // Diameter at which the fibre's intensity has fallen to 1/e².
    mode_field_diameter_um: positive(),
    tip_width_um: orderedSpan(),
    // The tip must still reach the goal when it comes out this much wider or narrower.
    width_error_um: positive(),
    maximum_loss_db: positive(),
  })
  .meta({ id: 'FibreTipGoal' });
const tip = z.strictObject({
  width_um: positive(),
  effective_index: positive(),
  // Share of the fibre's power that the tip's mode takes up, without reflection.
  overlap: z.number().gt(0).max(1),
});
export const FibreTipScanSchema = z
  .strictObject({
    cladding_index: positive(),
    grid_um: positive(),
    tips: z.array(tip).min(3),
    finer_grid_um: positive(),
    finer: z.array(tip),
  })
  .refine((s) => s.finer_grid_um < s.grid_um, 'the finer grid must be finer')
  .meta({ id: 'FibreTipScan' });
// A length in a shape: a number, or the name of a parameter the search may change.
const shapeLength = () => z.union([z.number(), name]);
/** A strip along x or y. Its edges run through the stations by monotone cubic interpolation,
 * which never overshoots, so limits that hold at the stations hold everywhere between them. */
export const ShapeStripSchema = z
  .strictObject({
    axis: z.enum(['x', 'y']),
    // Reflect the stations about 0 along the axis; they then start at 0.
    mirrored: z.boolean().default(false),
    stations: z
      .array(
        z.strictObject({
          at_um: shapeLength(),
          centre_um: shapeLength().default(0),
          width_um: shapeLength(),
        }),
      )
      .min(2),
  })
  .meta({ id: 'ShapeStrip' });
/** A straight guide that runs from the edge of the region outwards. */
export const ShapePortSchema = z
  .strictObject({
    side: z.enum(['west', 'east', 'south', 'north']),
    centre_um: z.number().default(0),
    width_um: positive(),
    // Share of the input power wanted here; ports without one only carry light away.
    target: z.number().gt(0).max(1).nullable().default(null),
  })
  .meta({ id: 'ShapePort' });
/** A planar device as data: what a 3D shape search may change, and what it must reach. */
export const ShapeGoalSchema = z
  .strictObject({
    name,
    stack: z.strictObject({
      core_index: positive(),
      cladding_index: positive(),
      thickness_um: positive(),
    }),
    wavelengths_um: z.array(positive()).min(1).max(41),
    // Full extent along x and y, centred on 0.
    region_um: z.tuple([positive(), positive()]),
    minimum_feature_um: positive(),
    parameters: z.record(
      name,
      z.tuple([z.number(), z.number()]).refine(([a, b]) => a < b, 'must be ordered'),
    ),
    start: z.record(name, z.number()),
    strips: z.array(ShapeStripSchema).min(1),
    input: ShapePortSchema,
    outputs: z.array(ShapePortSchema).min(1),
    // The device equals its own mirror image in y; strips off the axis are drawn on both sides.
    mirror_y: z.boolean().default(false),
    maximum_loss_db: positive(),
    max_evaluations: z.number().int().min(1).max(500).default(40),
  })
  .meta({ id: 'ShapeGoal' });
export const ShapeCandidateSchema = z.record(name, z.number()).meta({ id: 'ShapeCandidate' });
const shapeScore = z.strictObject({
  loss_db: z.number(),
  // Per scored output, the share of the light at each wavelength.
  transmission: z.array(z.array(z.number())),
});
/** What a shape search reports. Whether it met its goal is computed by the core, not claimed. */
export const ShapeResultSchema = z
  .strictObject({
    goal: name,
    // Fingerprint of the scorer, which a search cannot change.
    evaluator: z.string().regex(/^[0-9a-f]{16}$/),
    parameters: ShapeCandidateSchema,
    start: shapeScore,
    winner: shapeScore,
    layers: z.strictObject({
      search: z.number().int().positive(),
      final: z.number().int().positive(),
    }),
    outline_um: z.array(z.array(z.tuple([z.number(), z.number()]))).min(1),
    // Parameters with either a score or the reasons for a rejection.
    journal: z.array(z.record(z.string(), z.unknown())).min(1),
  })
  .meta({ id: 'ShapeResult' });
/** What was measured on a shape's layout file after it was written and read back. */
export const ShapeLayoutSchema = z
  .strictObject({
    drawing_problems: z.array(z.string()),
    // Area by which the file and the simulated shape differ.
    difference_um2: z.number().nonnegative(),
    width_violations: z.number().int().nonnegative(),
    space_violations: z.number().int().nonnegative(),
    pieces: z.number().int().nonnegative(),
    size_um: z.tuple([positive(), positive()]),
    port_widths_um: z.record(name, z.number().nonnegative()),
  })
  .meta({ id: 'ShapeLayout' });
/** One search of one task by one strategy. */
export const StrategyTrialSchema = z
  .strictObject({
    task: name,
    strategy: name,
    seed: z.number().int().nonnegative(),
    // Fingerprint of the scorer, which strategies cannot change.
    evaluator: z.string().regex(/^[0-9a-f]{16}$/),
    start_db: z.number(),
    best_db: z.number(),
    simulations: z.number().int().positive(),
    rejected: z.number().int().nonnegative(),
  })
  .refine((t) => t.best_db <= t.start_db, 'the start is scored, so the best cannot be worse')
  .meta({ id: 'StrategyTrial' });
/** A competition between search strategies; the verdict on it is computed, never submitted. */
export const StrategyRoundSchema = z
  .strictObject({
    baseline: name,
    strategies_sha256: z.string().regex(/^[0-9a-f]{64}$/),
    layers: z.number().int().positive(),
    max_simulations: z.number().int().positive(),
    // Mean gain below which two strategies count as equal.
    margin_db: positive().default(0.02),
    practice: z.array(StrategyTrialSchema).min(1),
    // Empty until a strategy has won on the practice tasks.
    held_out: z.array(StrategyTrialSchema).default([]),
  })
  .meta({ id: 'StrategyRound' });
export const PDKSchema = z
  .strictObject({
    schema_version: z.literal('1.0'),
    name: pdkName,
    description: z.string(),
    foundry: z.string().nullable(),
    database_unit_um: positive(),
    layers: z.record(
      name,
      z.tuple([z.number().int().nonnegative(), z.number().int().nonnegative()]),
    ),
    rules: z.strictObject({
      minimum_width_um: positive(),
      minimum_spacing_um: positive(),
      bend_radius_um: positive(),
    }),
    materials: z.record(name, MaterialSchema),
    cross_sections: z.record(name, CrossSectionSchema),
    electrodes: z.record(name, ElectrodesSchema).default({}),
    components: z.partialRecord(
      z.enum(['ideal_coupler', 'waveguide', 'phase_shifter', 'electro_optic_line']),
      PDKComponentSchema,
    ),
  })
  .meta({ id: 'PDK' });
export const TaskSchema = z
  .strictObject({ name, depends_on: z.array(name), backend: z.string() })
  .meta({ id: 'Task' });
export const EngineeringIRSchema = z
  .strictObject({
    schema_version: z.literal('3.0').default('3.0'),
    design_id: z.string().regex(/^[0-9a-f]{16}$/),
    specification: DesignSpecSchema,
    technology: PDKSchema,
    netlist: CircuitSchema,
    hierarchy: CircuitHierarchySchema.nullable().default(null),
    instance_paths: record(z.array(name).min(1)),
    operating_point: record(phase()).nullable().default(null),
    workflow: z.array(TaskSchema),
    layout_resolved: z.boolean().default(false),
    length_source: z.enum(['specification', 'layout']).default('specification'),
    assumptions: z.array(z.string()),
  })
  .meta({ id: 'EngineeringIR' });
export const PhysicalPortSchema = z
  .strictObject({
    center_um: z.tuple([z.number(), z.number()]),
    orientation_deg: z.number(),
    width_um: positive(),
    domain: z.enum(['optical', 'electrical']).default('optical'),
  })
  .meta({ id: 'PhysicalPort' });
export const ActuatorLayoutSchema = z
  .strictObject({
    centerline_um: z.tuple([z.tuple([z.number(), z.number()]), z.tuple([z.number(), z.number()])]),
    layer: z.tuple([z.number().int(), z.number().int()]),
    width_um: positive(),
  })
  .meta({ id: 'ActuatorLayout' });
export const LayoutResultSchema = z
  .strictObject({
    schema_version: z.literal('3.0'),
    top_cell: z.string(),
    technology: z.string(),
    core_layer: z.tuple([z.number().int(), z.number().int()]),
    lengths_um: record(positive()),
    centerlines_um: record(z.array(z.tuple([z.number(), z.number()])).min(2)),
    ports: record(record(PhysicalPortSchema)),
    extracted_circuit: CircuitSchema,
    bend_radius_um: positive(),
    actuators: record(ActuatorLayoutSchema).default({}),
    routers: record(z.enum(['steps', 'auto', 'bundle'])).default({}),
    // Layers of the electrodes drawn by electro-optic lines.
    electrode_layers: z.array(z.tuple([z.number().int(), z.number().int()])).default([]),
  })
  .meta({ id: 'LayoutResult' });
export const SimulationResultSchema = z
  .strictObject({
    schema_version: z.literal('3.0'),
    backend: z.string(),
    model_version: z.string(),
    wavelength_nm: z.array(positive()),
    ports: z.array(z.string()),
    s_real: z.array(z.array(z.array(z.number()))),
    s_imag: z.array(z.array(z.array(z.number()))),
    physical_calibration: z.literal('not_performed'),
  })
  .meta({ id: 'SimulationResult' });
/** Where the light goes as the voltage on one line changes and everything else stays. */
export const VoltageCurveSchema = z
  .strictObject({
    instance: name,
    wavelength_nm: positive(),
    input_port: name,
    output_ports: z.array(name).min(1),
    // Includes the voltage applied in the design.
    voltage_v: z.array(z.number()).min(3),
    // Share of the input light, per voltage and then per output port.
    power: z.array(z.array(z.number().nonnegative())),
  })
  .refine(
    (c) =>
      c.power.length === c.voltage_v.length &&
      c.power.every((row) => row.length === c.output_ports.length) &&
      c.voltage_v.every((v, i) => !i || v > c.voltage_v[i - 1]),
    'voltages rise and every one has a share for every output port',
  )
  .meta({ id: 'VoltageCurve' });
export const CheckResultSchema = z
  .strictObject({
    id: z.string(),
    status: z.enum(['pass', 'fail', 'not_run']),
    detail: z.string(),
    evidence: record(z.unknown()).default({}),
  })
  .meta({ id: 'CheckResult' });
export const VerificationReportSchema = z
  .strictObject({
    schema_version: z.literal('3.0').default('3.0'),
    design_id: z.string(),
    status: z.enum(['passed_with_limitations', 'failed']),
    checks: z.array(CheckResultSchema),
    foundry_signoff: z.literal(false).default(false),
    limitations: z.array(z.string()),
  })
  .meta({ id: 'VerificationReport' });
export const ArtifactSchema = z
  .strictObject({
    name: z.string(),
    sha256: z.string(),
    size_bytes: z.number().int(),
    media_type: z.string(),
  })
  .meta({ id: 'Artifact' });
export const RunResultSchema = z
  .strictObject({
    schema_version: z.literal('3.0').default('3.0'),
    run_id: z.string(),
    design_id: z.string(),
    artifact_directory: z.string(),
    status: z.enum(['completed', 'failed']),
    verification_status: z.enum(['passed_with_limitations', 'failed', 'not_run']),
    artifacts: z.array(ArtifactSchema),
    error: z.string().nullable().default(null),
  })
  .meta({ id: 'RunResult' });
export const ElectromagneticRequestSchema = z
  .strictObject({
    geometry_artifact: z.string(),
    wavelength_nm: z.array(positive()).min(1),
    material_map: record(z.string()),
    ports: z.array(z.string()),
  })
  .meta({ id: 'ElectromagneticRequest' });
export const ElectromagneticResultSchema = z
  .strictObject({
    backend: z.string(),
    model_artifact: z.string(),
    verification_artifact: z.string(),
  })
  .meta({ id: 'ElectromagneticResult' });
export const CircuitSimulationSchema = z
  .strictObject({
    tuning: TuningResultSchema.nullable().default(null),
    ir: EngineeringIRSchema,
    simulation: SimulationResultSchema,
    verification: VerificationReportSchema,
  })
  .meta({ id: 'CircuitSimulation' });
// Measured reference datasets and comparisons with a model.
const sha256 = z.string().regex(/^[0-9a-f]{64}$/);
const gitObject = z.string().regex(/^[0-9a-f]{40}$/);
// A path inside a dataset directory: relative, without '..'.
const datasetPath = z
  .string()
  .regex(/^(?!\/)(?!.*(^|\/)\.\.(\/|$))[A-Za-z0-9_.\-/ ]+$/, 'a relative path inside the dataset');
export const ReferenceFileSchema = z
  .strictObject({
    path: datasetPath,
    sha256,
    bytes: z.number().int().positive(),
    upstream_path: z.string().min(1),
    upstream_git_blob: gitObject,
  })
  .meta({ id: 'ReferenceFile' });
export const ReferencePathSchema = z
  .strictObject({
    layout: datasetPath,
    // Cell path of the waveguide's annotation in the layout.
    cell: z.string().min(1),
    length_um: positive(),
    bends: z.number().int().nonnegative(),
    radius_um: positive(),
    // Every bend has room for its full radius, so all bends of a radius are identical.
    full_bends: z.boolean(),
  })
  .meta({ id: 'ReferencePath' });
export const ReferenceDeviceSchema = z
  .strictObject({
    // The device ID, as the spectrum file's header states it.
    id: z.string().min(1),
    // primary devices decide the verdict; secondary ones are reported only; a normalizer's
    // spectrum divides the others'.
    role: z.enum(['primary', 'secondary', 'normalizer']),
    role_reason: z.string().min(1),
    spectrum: datasetPath,
    paths: z.array(ReferencePathSchema).min(1),
    normalizer: z.string().nullable(),
    // Design file (inside the dataset) whose simulated spectrum is fitted the same way.
    design: datasetPath.nullable(),
    input_port: name.nullable(),
    output_port: name.nullable(),
  })
  .meta({ id: 'ReferenceDevice' });
export const PreregistrationSchema = z
  .strictObject({
    registered_on: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
    // Each value below names exactly one procedure; an engine that does not implement it
    // refuses the dataset instead of choosing.
    method: z.literal('path_difference_group_delay'),
    quantity: z.literal('group_index'),
    reference_wavelength_nm: positive(),
    pdk: pdkName,
    cross_section: name,
    spectrum_format: z.literal('row_wise_sweep_csv'),
    channel_rule: z.literal('highest_median_power_same_for_normalizer'),
    window: z.strictObject({
      kernel: z.literal('boxcar_on_dbm_valid_mode'),
      smoothing_nm: positive(),
      within_db: positive(),
      validity_nm: range(),
    }),
    normalization: z.literal('divide_linear_power_by_smoothed_normalizer'),
    fit: z.literal('offset_quadratic_modulation_quadratic_phase_quadratic_uniform_weights'),
    uncertainty: z.strictObject({
      covariance: z.literal('jacobian_residual_variance_integrated_autocorrelation'),
      bootstrap: z.literal('residual_blocks_twice_integrated_autocorrelation'),
      resamples: z.number().int().min(2),
      seed: z.number().int().nonnegative(),
      combine: z.literal('larger'),
      consistency: z.literal('birge_ratio_over_primaries_when_above_one'),
    }),
    // The prediction under test, fixed by value and by the digest of every file it comes from
    // (repository paths); reference_model fails if any of them changes.
    model: z.strictObject({
      group_index: positive(),
      standard_uncertainty: positive(),
      files: z.record(z.string().min(1), sha256),
    }),
    minimum_fringes: positive(),
    simulated_tolerance: positive(),
    useful_relative_uncertainty: positive(),
    coverage_factor: positive(),
    // Dataset-level checks; any failure makes every verdict inconclusive.
    checks: z.array(z.string().min(1)).min(1),
    length_scaling: z.literal('weighted_fit_of_delay_on_path_difference'),
    verdict_rule: z.string().min(1),
    material_choice: z.string().min(1),
    blinding: z.string().min(1),
  })
  .meta({ id: 'Preregistration' });
export const ReferenceDatasetSchema = z
  .strictObject({
    schema_version: z.literal('1.0'),
    name: pdkName,
    description: z.string().min(1),
    upstream: z.strictObject({
      repository: z.url(),
      commit: gitObject,
      license: z.string().min(1),
      copyright: z.string().min(1),
      license_file: datasetPath,
    }),
    layout_annotation: z.strictObject({
      layer: z.tuple([z.number().int().nonnegative(), z.number().int().nonnegative()]),
      format: z.literal('siepic_spice_param'),
    }),
    files: z.array(ReferenceFileSchema).min(1),
    devices: z.array(ReferenceDeviceSchema).min(1),
    preregistration: PreregistrationSchema,
  })
  .meta({ id: 'ReferenceDataset' });
const verdict = z.enum(['pass', 'fail', 'inconclusive', 'not_compared']);
export const GroupDelayFitSchema = z
  .strictObject({
    group_delay_ps: positive(),
    standard_uncertainty_ps: z.number().nonnegative(),
    covariance_uncertainty_ps: z.number().nonnegative(),
    bootstrap_uncertainty_ps: z.number().nonnegative(),
    correlation_inflation: z.number().min(1),
    group_index: positive(),
    group_index_standard_uncertainty: z.number().nonnegative(),
    dispersion_ps_per_thz: z.number(),
    fringes: z.number().nonnegative(),
    relative_residual: z.number().nonnegative(),
    converged: z.boolean(),
    window_nm: range(),
  })
  .meta({ id: 'GroupDelayFit' });
export const DeviceComparisonSchema = z
  .strictObject({
    device: z.string().min(1),
    role: z.enum(['primary', 'secondary']),
    path_difference_um: positive(),
    normalizer: z.string(),
    channel: z.string().nullable(),
    normalizer_channel: z.string().nullable(),
    measured: GroupDelayFitSchema.nullable(),
    simulated: GroupDelayFitSchema.nullable(),
    predicted_group_index: positive(),
    // The measured uncertainty after the Birge ratio, if one applied.
    measured_standard_uncertainty: z.number().nonnegative().nullable(),
    difference: z.number().nullable(),
    expanded_uncertainty: z.number().nonnegative().nullable(),
    verdict,
    reason: z.string().min(1),
  })
  .meta({ id: 'DeviceComparison' });
export const ComparisonReportSchema = z
  .strictObject({
    schema_version: z.literal('1.0'),
    dataset: pdkName,
    upstream_commit: gitObject,
    // Digest of the canonical JSON of the pre-registration and the device records.
    registration_sha256: sha256,
    pdk: pdkName,
    cross_section: name,
    checks: z.array(CheckResultSchema),
    model: z.strictObject({
      group_index: positive(),
      standard_uncertainty: z.number().nonnegative(),
      relative_expanded_uncertainty: z.number().nonnegative(),
      budget: z.array(z.strictObject({ quantity: z.string(), contribution: z.number() })),
      sensitivity: z.string(),
    }),
    devices: z.array(DeviceComparisonSchema),
    overall: z.strictObject({
      devices: z.number().int().nonnegative(),
      measured_group_index: z.number().nullable(),
      standard_uncertainty: z.number().nonnegative().nullable(),
      birge_ratio: z.number().nonnegative().nullable(),
      difference: z.number().nullable(),
      expanded_uncertainty: z.number().nonnegative().nullable(),
      verdict,
      reason: z.string().min(1),
    }),
    // Group delay against path difference over the compared primaries: the slope gives n_g
    // independently of any delay common to both paths, which the intercept measures.
    length_scaling: z
      .strictObject({
        devices: z.number().int().nonnegative(),
        group_index: z.number(),
        group_index_standard_uncertainty: z.number().nonnegative(),
        intercept_ps: z.number(),
        intercept_standard_uncertainty_ps: z.number().nonnegative(),
        intercept_consistent_with_zero: z.boolean(),
      })
      .nullable(),
    not_compared: z.array(z.strictObject({ quantity: z.string(), reason: z.string() })),
    limitations: z.array(z.string()),
  })
  .meta({ id: 'ComparisonReport' });

export const Contracts = {
  TuningSpec: TuningSpecSchema,
  TuningCandidate: TuningCandidateSchema,
  TuningResult: TuningResultSchema,
  ResolvedTuningVariable: ResolvedTuningVariableSchema,
  ...PhysicsContracts,
  DesignSpec: DesignSpecSchema,
  PhaseControl: PhaseControlSchema,
  VoltageControl: VoltageControlSchema,
  ActuatorLayout: ActuatorLayoutSchema,
  Placement: PlacementSchema,
  RouteStep: RouteStepSchema,
  Route: RouteSchema,
  Bundle: BundleSchema,
  LayoutConstraint: LayoutConstraintSchema,
  LayoutPlan: LayoutPlanSchema,
  Measurement: MeasurementSchema,
  Port: PortSchema,
  Component: ComponentSchema,
  Endpoint: EndpointSchema,
  Connection: ConnectionSchema,
  Circuit: CircuitSchema,
  ModuleInstance: ModuleInstanceSchema,
  CircuitDefinition: CircuitDefinitionSchema,
  CircuitHierarchy: CircuitHierarchySchema,
  FlattenedCircuit: FlattenedCircuitSchema,
  Source: SourceSchema,
  ElectroOptic: ElectroOpticSchema,
  Material: MaterialSchema,
  ModeModel: ModeModelSchema,
  Variation: VariationSchema,
  CrossSectionVariation: CrossSectionVariationSchema,
  CrossSection: CrossSectionSchema,
  ModulationModel: ModulationModelSchema,
  Electrodes: ElectrodesSchema,
  PDKComponent: PDKComponentSchema,
  PDK: PDKSchema,
  Task: TaskSchema,
  EngineeringIR: EngineeringIRSchema,
  PhysicalPort: PhysicalPortSchema,
  LayoutResult: LayoutResultSchema,
  SimulationResult: SimulationResultSchema,
  VoltageCurve: VoltageCurveSchema,
  CheckResult: CheckResultSchema,
  VerificationReport: VerificationReportSchema,
  Artifact: ArtifactSchema,
  RunResult: RunResultSchema,
  CircuitSimulation: CircuitSimulationSchema,
  ElectromagneticRequest: ElectromagneticRequestSchema,
  ElectromagneticResult: ElectromagneticResultSchema,
  LineGoal: LineGoalSchema,
  LineCandidate: LineCandidateSchema,
  FibreTipGoal: FibreTipGoalSchema,
  FibreTipScan: FibreTipScanSchema,
  ShapeGoal: ShapeGoalSchema,
  ShapeCandidate: ShapeCandidateSchema,
  ShapeResult: ShapeResultSchema,
  ShapeLayout: ShapeLayoutSchema,
  StrategyTrial: StrategyTrialSchema,
  StrategyRound: StrategyRoundSchema,
  ReferenceFile: ReferenceFileSchema,
  ReferencePath: ReferencePathSchema,
  ReferenceDevice: ReferenceDeviceSchema,
  Preregistration: PreregistrationSchema,
  ReferenceDataset: ReferenceDatasetSchema,
  GroupDelayFit: GroupDelayFitSchema,
  DeviceComparison: DeviceComparisonSchema,
  ComparisonReport: ComparisonReportSchema,
};
export type DesignSpec = z.infer<typeof DesignSpecSchema>;
export type LayoutPlan = z.infer<typeof LayoutPlanSchema>;
export type PhaseControl = z.infer<typeof PhaseControlSchema>;
export type TuningResult = z.infer<typeof TuningResultSchema>;
export type ResolvedTuningVariable = z.infer<typeof ResolvedTuningVariableSchema>;
export type EngineeringIR = z.infer<typeof EngineeringIRSchema>;
export type LineGoal = z.infer<typeof LineGoalSchema>;
export type LineCandidate = z.infer<typeof LineCandidateSchema>;
export type FibreTipGoal = z.infer<typeof FibreTipGoalSchema>;
export type FibreTipScan = z.infer<typeof FibreTipScanSchema>;
export type ShapeGoal = z.infer<typeof ShapeGoalSchema>;
export type ShapeCandidate = z.infer<typeof ShapeCandidateSchema>;
export type ShapeResult = z.infer<typeof ShapeResultSchema>;
export type ShapeLayout = z.infer<typeof ShapeLayoutSchema>;
export type StrategyTrial = z.infer<typeof StrategyTrialSchema>;
export type StrategyRound = z.infer<typeof StrategyRoundSchema>;
export type PDK = z.infer<typeof PDKSchema>;
export type Circuit = z.infer<typeof CircuitSchema>;
export type CircuitHierarchy = z.infer<typeof CircuitHierarchySchema>;
export type CircuitDefinition = z.infer<typeof CircuitDefinitionSchema>;
export type FlattenedCircuit = z.infer<typeof FlattenedCircuitSchema>;
export type Endpoint = z.infer<typeof EndpointSchema>;
export type LayoutResult = z.infer<typeof LayoutResultSchema>;
export type VoltageCurve = z.infer<typeof VoltageCurveSchema>;
export type SimulationResult = z.infer<typeof SimulationResultSchema>;
export type CheckResult = z.infer<typeof CheckResultSchema>;
export type VerificationReport = z.infer<typeof VerificationReportSchema>;
export type RunResult = z.infer<typeof RunResultSchema>;
export type ReferenceDataset = z.infer<typeof ReferenceDatasetSchema>;
export type ComparisonReport = z.infer<typeof ComparisonReportSchema>;
