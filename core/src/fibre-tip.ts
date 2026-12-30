/** The narrow end of a guide at the chip's edge, where light arrives from a fibre. Python solves
 * the mode of each width; which width is chosen, and whether it is good enough, is decided here. */
import {
  FibreTipGoalSchema,
  FibreTipScanSchema,
  type FibreTipGoal,
  type FibreTipScan,
} from './contracts.js';
import { loadPDK } from './pdk.js';

export interface CompiledTipGoal {
  goal: FibreTipGoal;
  /** The film left at the tip, and what surrounds it. */
  thickness_um: number;
  film: unknown;
  cladding: unknown;
  widths_um: number[];
}
const round = (v: number) => Number(v.toFixed(4));

export function compileTipGoal(input: unknown): CompiledTipGoal {
  const goal = FibreTipGoalSchema.parse(input);
  const pdk = loadPDK(goal.pdk);
  const section = pdk.cross_sections[goal.cross_section];
  if (!section) throw new Error(`Unknown cross-section ${goal.cross_section}.`);
  if (!section.slab_thickness_um) throw new Error('The tip is made of the slab of a rib guide.');
  const [low, high] = goal.tip_width_um;
  if (low < pdk.rules.minimum_width_um)
    throw new Error(`The tip is below the PDK minimum width ${pdk.rules.minimum_width_um} µm.`);
  if (!section.core_material || !section.cladding_material)
    throw new Error('The cross-section does not name its materials.');
  const film = pdk.materials[section.core_material];
  const cladding = pdk.materials[section.cladding_material];
  for (const m of [film, cladding])
    if (
      !('validity_wavelength_um' in m) ||
      goal.wavelength_um < m.validity_wavelength_um[0] ||
      goal.wavelength_um > m.validity_wavelength_um[1]
    )
      throw new Error('The wavelength is outside the range of a material model.');
  // Every candidate is also solved with the width error either way, so the scan steps by it.
  const steps = Math.floor((high - low) / goal.width_error_um + 1e-9);
  if (steps > 60) throw new Error('The width range is more than 60 times the width error.');
  const widths = Array.from({ length: steps + 3 }, (_, i) =>
    round(low + (i - 1) * goal.width_error_um),
  );
  if (widths[0] <= 0) throw new Error('The width error is larger than the narrowest tip.');
  return { goal, thickness_um: section.slab_thickness_um, film, cladding, widths_um: widths };
}
export interface TipResult {
  tip_width_um: number;
  loss_db: number;
  worst_loss_db: number;
  meets_goal: boolean;
  candidates: { width_um: number; loss_db: number | null; worst_loss_db: number | null }[];
}
/** Loss may change by this much between the two finest grids. */
const GRID_DB = 0.03;

export function judgeTipScan(goalInput: unknown, scanInput: unknown): TipResult {
  const { goal, widths_um: widths } = compileTipGoal(goalInput);
  const scan: FibreTipScan = FibreTipScanSchema.parse(scanInput);
  const problems: string[] = [];
  if (scan.tips.length !== widths.length || scan.tips.some((t, i) => t.width_um !== widths[i]))
    problems.push('the scan does not hold the requested widths');
  // A mode below the cladding's index is not held by the tip, whatever its overlap says.
  const loss = scan.tips.map((t) =>
    t.effective_index > scan.cladding_index ? -10 * Math.log10(t.overlap) : null,
  );
  if (problems.length) throw new Error(`Scan refused: ${problems.join('; ')}`);
  const candidates = widths.slice(1, -1).map((width_um, i) => {
    const near = loss.slice(i, i + 3);
    const worst = near.includes(null) ? null : Math.max(...(near as number[]));
    return { width_um, loss_db: loss[i + 1], worst_loss_db: worst };
  });
  const usable = candidates.filter((c) => c.worst_loss_db !== null);
  if (!usable.length) throw new Error('No tip in this range guides light.');
  const best = usable.reduce((a, b) => (b.worst_loss_db! < a.worst_loss_db! ? b : a));
  const fine = scan.finer.find((t) => t.width_um === best.width_um);
  if (!fine) throw new Error(`Solve ${best.width_um} µm again on the finer grid.`);
  const change = Math.abs(-10 * Math.log10(fine.overlap) - best.loss_db!);
  if (change > GRID_DB)
    throw new Error(`The loss still changes by ${change.toFixed(3)} dB between grids.`);
  return {
    tip_width_um: best.width_um,
    loss_db: best.loss_db!,
    worst_loss_db: best.worst_loss_db!,
    meets_goal: best.worst_loss_db! <= goal.maximum_loss_db,
    candidates,
  };
}
