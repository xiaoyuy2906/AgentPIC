import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { projectRoot } from '../src/paths.js';
import { reportHTML, summaryText, type RunSummary } from '../src/report.js';
import { compile } from '../src/compiler.js';
import { Runtime } from '../src/runtime.js';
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
    assert.match(text!, /NOTE Computed with ideal, loss-free parts/);
    assert.match(text!, /nearest peak +1550 nm/);
    assert.match(text!, /lowest between peaks +11\.\d %/);
    assert.match(text!.split('\n')[1], /NOTE Do not make this layout as it is/);
  } finally {
    await rm(runs, { recursive: true });
  }
});
test('one drawn shape for a range of ratios is flagged; a cell with one ratio is not', async () => {
  const read = async (name: string) =>
    compile(JSON.parse(await readFile(path.join(projectRoot, `designs/${name}.json`), 'utf8')));
  const [flag] = drawnCellChecks(await read('ring'));
  assert.equal(flag.id, 'drawn_cells_match_models');
  assert.equal(flag.status, 'not_run');
  for (const name of ['mzm', 'mzm_ltoi'])
    assert.deepEqual(drawnCellChecks(await read(name)), [], name);
});
