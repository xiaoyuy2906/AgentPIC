/** From a finished shape search to a layout file and a report. Python draws and measures the file;
 * whether it is the simulated shape and can be made is decided here. */
import { randomUUID } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { pythonRequest } from './backends.js';
import { canonical, sha256 } from './compiler.js';
import {
  ShapeLayoutSchema,
  ShapeResultSchema,
  type ShapeGoal,
  type ShapeLayout,
} from './contracts.js';
import { reportHTML, summaryText, type RunSummary } from './report.js';
import { compileShapeCandidates, compileShapeGoal } from './shape-goal.js';
import { checkShapeResult, type CheckedResult } from './shape-result.js';

/** Rounding to the 1 nm grid may move an edge, but only by about that much. */
const DIFFERENCE_UM2 = 0.001;
const WIDTH_UM = 0.002;

export function judgeShapeLayout(goal: ShapeGoal, input: unknown): Record<string, boolean> {
  const measured: ShapeLayout = ShapeLayoutSchema.parse(input);
  const widths = measured.port_widths_um;
  const ports = [
    ['in', goal.input] as const,
    ...goal.outputs.map((p, i) => [`out${i}`, p] as const),
  ];
  return {
    drawn_without_problems: measured.drawing_problems.length === 0,
    layout_is_the_simulated_shape: measured.difference_um2 <= DIFFERENCE_UM2,
    minimum_width: measured.width_violations === 0,
    minimum_spacing: measured.space_violations === 0,
    one_connected_piece: measured.pieces === 1,
    ports_reach_the_edge:
      Object.keys(widths).length === ports.length &&
      ports.every(([name, p]) => Math.abs((widths[name] ?? 0) - p.width_um) <= WIDTH_UM),
  };
}
export function summarizeShape(
  goal: ShapeGoal,
  result: ReturnType<typeof ShapeResultSchema.parse>,
  checked: CheckedResult,
  checks: Record<string, boolean>,
): RunSummary {
  const grid = goal.wavelengths_um.map((w) => Number((1000 * w).toFixed(3)));
  const centre = Math.floor(grid.length / 2);
  const scored = goal.outputs.flatMap((p, i) => (p.target ? [`out${i}`] : []));
  const loss = (v: number) => `${v.toFixed(3)} dB`;
  const { stack } = goal;
  return {
    title: goal.name,
    input: 'in',
    wavelength_nm: grid[centre],
    outputs: scored.map((port, i) => {
      const sweep = result.winner.transmission[i];
      return { port, share: sweep[centre], sweep };
    }),
    design: [
      { label: 'Core thickness', value: `${stack.thickness_um} µm` },
      { label: 'Index, core / cladding', value: `${stack.core_index} / ${stack.cladding_index}` },
      { label: 'Smallest feature allowed', value: `${goal.minimum_feature_um} µm` },
      ...Object.entries(result.parameters).map(([label, v]) => ({
        label: `Shape parameter ${label}`,
        value: `${v} µm`,
      })),
    ],
    results: [
      { label: 'Mean loss over all wavelengths', value: loss(result.winner.loss_db) },
      { label: 'Loss of the starting shape', value: loss(result.start.loss_db) },
      {
        label: `Goal: at most ${goal.maximum_loss_db} dB`,
        value: checked.meets_goal ? 'met' : 'missed',
      },
      { label: '3D simulations in the search', value: String(checked.simulations) },
    ],
    checks: {
      pass: Object.values(checks).filter(Boolean).length,
      fail: Object.keys(checks).filter((k) => !checks[k]),
      not_run: [
        'foundry_drc: The layer numbers belong to no foundry.',
        'fabrication_tolerance: Only the exact shape was simulated.',
        'measurement: Nothing has been made or measured.',
      ],
    },
    headline: checked.meets_goal ? 'goal met' : 'layout written, but the loss goal was missed',
    cautions: goal.outputs.some((p) => !p.target)
      ? ['Light leaking into the other ports was not recorded.']
      : [],
    note: 'Simulated in 3D. The accuracy of these losses is about 0.02 dB.',
  };
}
export async function layoutShape(goalInput: unknown, input: unknown, runsDir = 'runs') {
  // The stored file also carries the core's earlier verdict, which is computed again here.
  const claimed = { ...(input as Record<string, unknown>) };
  for (const key of ['meets_goal', 'improved', 'simulations', 'rejected']) delete claimed[key];
  const goal = compileShapeGoal(goalInput);
  const checked = checkShapeResult(goalInput, claimed);
  const result = ShapeResultSchema.parse(claimed);
  const [{ strips }] = compileShapeCandidates(goalInput, [result.parameters]);
  const id = `${sha256(canonical({ goal, result })).slice(0, 16)}-${randomUUID().replaceAll('-', '').slice(0, 12)}`;
  const directory = path.join(path.resolve(runsDir), id);
  await mkdir(directory, { recursive: true });
  const measured = await pythonRequest({
    operation: 'shape_layout',
    goal,
    strips,
    outline_um: result.outline_um,
    directory,
  });
  const checks = judgeShapeLayout(goal, measured);
  const summary = summarizeShape(goal, result, checked, checks);
  const passed = summary.checks.fail.length === 0;
  const grid = goal.wavelengths_um.map((w) => 1000 * w);
  const svg = await readFile(path.join(directory, 'layout.svg'), 'utf8');
  const save = (name: string, data: unknown) =>
    writeFile(path.join(directory, name), JSON.stringify(data, null, 2) + '\n');
  await save('goal.json', goalInput);
  await save('search.json', { ...result, ...checked });
  await save('verification.json', { passed, checks, not_run: summary.checks.not_run, measured });
  await writeFile(path.join(directory, 'report.html'), reportHTML(summary, grid, svg));
  const status = passed ? ('completed' as const) : ('failed' as const);
  const text = summaryText(summary, {
    status,
    artifact_directory: directory,
    artifacts: [{ name: 'design.gds' }],
    error: null,
  });
  return { status, artifact_directory: directory, checks, text };
}
