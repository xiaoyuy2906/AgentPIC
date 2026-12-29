import assert from 'node:assert/strict';
import { test } from 'node:test';
import { reportHTML, type RunSummary } from '../src/report.js';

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
