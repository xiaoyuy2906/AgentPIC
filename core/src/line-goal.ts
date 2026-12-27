/** The gate of the electrode search: nothing is simulated that does not parse and compile here. */
import { compile } from './compiler.js';
import {
  LineCandidateSchema,
  LineGoalSchema,
  PDKSchema,
  type EngineeringIR,
  type LineCandidate,
  type LineGoal,
  type PDK,
} from './contracts.js';
import { electrodeProblems } from './pdk.js';

export interface CompiledLineGoal {
  goal: LineGoal;
  instance: string;
  electrodes: string;
  ir: EngineeringIR;
}
export function compileLineGoal(input: unknown): CompiledLineGoal {
  const goal = LineGoalSchema.parse(input);
  const ir = compile(goal.design);
  const lines = ir.netlist.instances.filter((i) => i.voltage_control);
  if (lines.length !== 1)
    throw new Error('A line goal needs a design with one voltage-driven line.');
  const [line] = lines;
  const allowed = ir.technology.components[line.kind]?.validity.parameters.length_um;
  if (allowed && (goal.length_um[0] < allowed[0] || goal.length_um[1] > allowed[1]))
    throw new Error(`Line length must stay inside the model validity ${allowed.join('–')} µm.`);
  return { goal, instance: line.name, electrodes: line.voltage_control!.electrodes, ir };
}
/** The PDK with one candidate in place of the design's electrodes; its old model is dropped. */
const candidatePDK = (pdk: PDK, electrodes: string, candidate: LineCandidate): PDK =>
  PDKSchema.parse({
    ...pdk,
    electrodes: {
      [electrodes]: { ...pdk.electrodes[electrodes], ...candidate, modulation: null },
    },
  });
export interface CheckedCandidate {
  candidate: unknown;
  problems: string[];
}
export function compileLineCandidates(goalInput: unknown, candidates: unknown): CheckedCandidate[] {
  const { goal, electrodes, ir } = compileLineGoal(goalInput);
  if (!Array.isArray(candidates)) throw new Error('Candidates must be a list.');
  return candidates.map((input: unknown) => {
    const parsed = LineCandidateSchema.safeParse(input);
    if (!parsed.success)
      return {
        candidate: input,
        problems: parsed.error.issues.map((i) => `${i.path.join('.')}: ${i.message}`),
      };
    const candidate = parsed.data;
    const pdk = candidatePDK(ir.technology, electrodes, candidate);
    const problems = electrodeProblems(pdk);
    for (const key of ['signal_width_um', 'gap_um'] as const)
      if (candidate[key] < goal[key][0] || candidate[key] > goal[key][1])
        problems.push(`${key} is outside the goal's range`);
    if (candidate.gap_um < pdk.rules.minimum_spacing_um)
      problems.push('gap is below the PDK minimum spacing');
    if (candidate.signal_width_um < pdk.rules.minimum_width_um)
      problems.push('signal is below the PDK minimum width');
    const guide = pdk.cross_sections[pdk.electrodes[electrodes].cross_section];
    const clearance = (candidate.gap_um - guide.width_um) / 2;
    if (clearance < goal.minimum_metal_to_guide_um - 1e-9)
      problems.push(`metal is ${clearance.toFixed(3)} µm from the guide`);
    return { candidate, problems };
  });
}
