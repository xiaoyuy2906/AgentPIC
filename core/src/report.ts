/** One readable page per run: the drawn design and its simulation. Nothing new is computed here. */
import { componentMode, heaterPoint } from './pdk.js';
import type {
  EngineeringIR,
  RunResult,
  SimulationResult,
  VerificationReport,
  VoltageCurve,
} from './contracts.js';

export interface Fact {
  label: string;
  value: string;
}
export interface RunSummary {
  title: string;
  input: string;
  wavelength_nm: number;
  /** Share of the input light leaving each other port at the design wavelength, with its sweep. */
  outputs: { port: string; share: number; sweep: number[] }[];
  /** The same light against the voltage on one line. */
  curves?: VoltageCurve[];
  design: Fact[];
  results: Fact[];
  checks: { pass: number; fail: string[]; not_run: string[] };
  note?: string;
  /** What a reader would otherwise get wrong. */
  cautions?: string[];
  /** Replaces the run's status in the first line when that alone would mislead. */
  headline?: string;
}
/** A heater that must run hotter than this above the chip gets a warning. */
const HOT_K = 300;
const COLORS = [
  '#257de0',
  '#f47230',
  '#00b894',
  '#f2a600',
  '#ee7fac',
  '#008a17',
  '#6a4ce2',
  '#ec4647',
];
const DARK = [
  '#338ced',
  '#e76624',
  '#00a888',
  '#d28e05',
  '#e24d8b',
  '#0aac23',
  '#9887ef',
  '#eb6263',
];
const escape = (text: string) => text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const number = (value: number, digits = 4) => String(Number(value.toPrecision(digits)));
const percent = (share: number) => `${(100 * share).toFixed(1)} %`;

export function summarize(
  ir: EngineeringIR,
  simulation: SimulationResult,
  verification?: VerificationReport,
  curves: VoltageCurve[] = [],
): RunSummary {
  const { wavelength_nm: grid, ports } = simulation;
  const target = ir.specification.wavelength_nm;
  const centre = grid.reduce(
    (b, w, i) => (Math.abs(w - target) < Math.abs(grid[b] - target) ? i : b),
    0,
  );
  const outputs = ports.slice(1).map((port, i) => {
    const sweep = grid.map(
      (_, k) => simulation.s_real[k][i + 1][0] ** 2 + simulation.s_imag[k][i + 1][0] ** 2,
    );
    return { port, share: sweep[centre], sweep };
  });
  const design: Fact[] = [
    { label: 'Process', value: ir.technology.name },
    { label: 'Wavelength', value: `${number(target, 6)} nm` },
  ];
  const results: Fact[] = [];
  const cautions: string[] = [];
  const targets = ir.specification.tuning?.targets ?? [];
  // One wavelength is the table below; several are channels, each with its own way out.
  if (new Set(targets.map((t) => t.wavelength_nm)).size > 1)
    for (const t of targets) {
      const k = grid.findIndex((w) => Math.abs(w - t.wavelength_nm) < 1e-6);
      const [o, i] = [ports.indexOf(t.output_port), ports.indexOf(t.input_port)];
      if (k < 0) continue;
      const share = simulation.s_real[k][o][i] ** 2 + simulation.s_imag[k][o][i] ** 2;
      results.push({
        label: `${number(t.wavelength_nm, 6)} nm, ${t.input_port} to ${t.output_port}`,
        value: `${(100 * share).toFixed(1)} %`,
      });
    }
  for (const instance of ir.netlist.instances) {
    const { name, length_um: length, phase_control: phase, voltage_control: voltage } = instance;
    if (length) design.push({ label: `${name}: length`, value: `${number(length, 6)} µm` });
    if (phase) {
      design.push({ label: `${name}: phase held at`, value: `${number(phase.phase_rad)} rad` });
      const { phase_rad, active_length_um } = phase;
      const heater = heaterPoint(ir.technology, instance.kind, phase_rad, active_length_um);
      if (phase_rad)
        cautions.push(
          `These results hold only while the tuning section ${name} is kept at ${number(phase_rad)} rad. ${heater ? `By simulation its heater needs ${number(heater.power_mw, 3)} mW for that; the voltage is not known.` : 'The heater power or voltage for that is not known.'}`,
        );
      if (heater) {
        results.push({ label: `${name}: heater power`, value: `${number(heater.power_mw, 3)} mW` });
        results.push({
          label: `${name}: heater above chip`,
          value: `${Math.round(heater.rise_k)} °C`,
        });
        if (heater.rise_k > HOT_K)
          cautions.push(
            `The heater of ${name} would run ${Math.round(heater.rise_k)} °C hotter than the chip and may burn out. At the same power, a heater of ${Math.ceil((active_length_um * heater.rise_k) / HOT_K / 10) * 10} µm instead of ${active_length_um} µm would stay below ${HOT_K} °C.`,
          );
      }
    }
    if (voltage) {
      design.push({ label: `${name}: electrodes`, value: voltage.electrodes });
      design.push({ label: `${name}: voltage applied`, value: `${number(voltage.voltage_v)} V` });
      const model = ir.technology.electrodes[voltage.electrodes]?.modulation;
      if (model && length) {
        // The two arms are driven in opposite directions, so each needs half of the phase.
        const switching = model.single_arm_vpi_length_v_cm / (2 * length * 1e-4);
        results.push({
          label: `${name}: voltage to switch (Vπ)`,
          value: `${number(switching, 3)} V`,
        });
        if (Math.abs(voltage.voltage_v) < 0.99 * switching && voltage.voltage_v)
          cautions.push(
            `Shown at ${number(voltage.voltage_v)} V, between the two switch positions: 0 V sends the light to one output and ${number(switching, 3)} V to the other.`,
          );
        results.push({ label: `${name}: bandwidth`, value: 'not computed' });
        results.push({ label: `${name}: impedance`, value: `${number(model.impedance_ohm, 3)} Ω` });
      }
    }
  }
  const checks = verification?.checks ?? [];
  for (const { id, evidence } of checks.filter((c) => c.id.startsWith('resonances_'))) {
    const list = (key: string) => (Array.isArray(evidence[key]) ? (evidence[key] as number[]) : []);
    const [found, widths, spacing] = [
      list('resonances_nm'),
      list('half_maximum_widths_nm'),
      list('spacing_nm'),
    ];
    if (!found.length) continue;
    const near = found.reduce(
      (b, w, i) => (Math.abs(w - target) < Math.abs(found[b] - target) ? i : b),
      0,
    );
    const where = id.slice('resonances_'.length).replace('_to_', ' to ');
    const row = (label: string, v?: number, digits = 3) =>
      v !== undefined &&
      results.push({ label: `${where}: ${label}`, value: `${number(v, digits)} nm` });
    row('nearest peak', found[near], 7);
    row('peak width', widths[near]);
    row('peak spacing', spacing[Math.min(near, spacing.length - 1)]);
  }
  for (const o of outputs) {
    // Between its peaks a filter still lets some light through.
    if (checks.some((c) => c.id === `resonances_${ports[0]}_to_${o.port}`))
      results.push({
        label: `${ports[0]} to ${o.port}: lowest between peaks`,
        value: percent(Math.min(...o.sweep)),
      });
  }
  const placeholder = checks.some(
    (c) => c.id === 'drawn_cells_match_models' && c.status === 'not_run',
  );
  if (placeholder)
    cautions.unshift(
      'Do not make this layout as it is: its couplers are placeholders, drawn the same whatever split they were given. The simulation used the split asked for; the drawn chip would not.',
    );
  const ideal = checks.find((c) => c.id === 'electromagnetic_characterization')?.evidence
    .uncharacterized;
  if (Array.isArray(ideal) && ideal.length)
    cautions.push(
      `Computed with ideal, loss-free parts (${ideal.join(', ')}); a real chip loses more light.`,
    );
  if (
    !(Array.isArray(ideal) && ideal.length) &&
    ir.netlist.instances.some(
      (i) =>
        ir.technology.components[i.kind]?.coupling ||
        componentMode(ir.technology, i.kind)?.loss_db_per_cm === 0,
    )
  )
    cautions.push('Computed with loss-free guides and couplers; a real chip loses more light.');
  const total = outputs.reduce((sum, o) => sum + o.share, 0);
  if (total > 0)
    results.push({
      label: 'Light lost in the circuit',
      value: `${Math.abs(-10 * Math.log10(total)).toFixed(2)} dB`,
    });
  const ids = (status: string) => checks.filter((c) => c.status === status).map((c) => c.id);
  return {
    title: ir.specification.name,
    input: ports[0],
    wavelength_nm: grid[centre],
    outputs,
    curves,
    design,
    results,
    checks: {
      pass: ids('pass').length,
      fail: checks.filter((c) => c.status === 'fail').map((c) => `${c.id}: not met: ${c.detail}`),
      not_run: checks.filter((c) => c.status === 'not_run').map((c) => `${c.id}: ${c.detail}`),
    },
    cautions,
    ...(placeholder && !ids('fail').length
      ? { headline: 'simulated, with a placeholder layout' }
      : {}),
  };
}

/** What a person reads in the terminal. */
export function summaryText(
  s: RunSummary,
  run: Pick<RunResult, 'status' | 'artifact_directory' | 'error'> & {
    artifacts: { name: string }[];
  },
): string {
  const facts = (rows: Fact[]) => rows.map((r) => `  ${r.label.padEnd(34)}${r.value}`);
  return [
    `${s.title}: ${s.headline ?? run.status}`,
    ...(s.cautions ?? []).map((c) => `  NOTE ${c}`),
    '',
    'Design',
    ...facts(s.design),
    '',
    `Simulation, light entering ${s.input} at ${s.wavelength_nm} nm`,
    ...facts([
      ...s.outputs.map((o) => ({ label: `leaves at ${o.port}`, value: percent(o.share) })),
      ...s.results,
    ]),
    '',
    `Checks: ${s.checks.pass} pass, ${s.checks.fail.length} fail, ${s.checks.not_run.length} not run`,
    ...s.checks.fail.map((id) => `  FAIL ${id}`),
    ...s.checks.not_run.map((c) => `  not run  ${c}`),
    ...(run.error ? [`Error: ${run.error}`] : []),
    '',
    `Open ${run.artifact_directory}/report.html`,
    ...(run.artifacts.some((a) => a.name === 'design.gds')
      ? [`GDS  ${run.artifact_directory}/design.gds`]
      : []),
  ].join('\n');
}

function drawing(svg: string): string {
  const box = /viewBox="([^"]+)"/.exec(svg)?.[1].split(/\s+/).map(Number);
  if (!box) return '';
  const [x, y, width, height] = box;
  const inner = svg.replace(/^[\s\S]*?<svg[^>]*>/, '').replace(/<\/svg>\s*$/, '');
  const view = (w: number, label: string) =>
    `<figure><svg viewBox="${x} ${y} ${w} ${height}" role="img" aria-label="${label}"><use href="#chip"/></svg><figcaption>${label}</figcaption></figure>`;
  const size = `drawing area ${number(width, 4)} × ${number(height, 4)} µm`;
  // A long chip is a hairline when shown whole, so its first part is shown enlarged as well.
  const zoom = width > 5 * height ? view(2.6 * height, 'Left end, enlarged') : '';
  return `<svg width="0" height="0" aria-hidden="true"><defs><g id="chip">${inner}</g></defs></svg>${view(width, `Whole layout, ${size}`)}${zoom}`;
}

interface Axis {
  /** Unique on the page. */
  id: string;
  title: string;
  unit: string;
  label: string;
}
function plot(series: { port: string; sweep: number[] }[], grid: number[], axis: Axis): string {
  const [w, h, left, right, top, bottom] = [860, 300, 52, 90, 14, 40];
  const [first, last] = [grid[0], grid[grid.length - 1]];
  const px = (v: number) => left + ((v - first) / (last - first || 1)) * (w - left - right);
  const py = (v: number) => top + (1 - v) * (h - top - bottom);
  const shown = series.slice(0, COLORS.length);
  const rows = [0, 0.25, 0.5, 0.75, 1].map(
    (v) =>
      `<line class="${v ? 'grid' : 'axis'}" x1="${left}" x2="${w - right}" y1="${py(v)}" y2="${py(v)}"/><text x="${left - 8}" y="${py(v) + 4}" text-anchor="end">${v * 100}%</text>`,
  );
  const columns = [0, 0.25, 0.5, 0.75, 1].map((f) => {
    const v = first + f * (last - first);
    return `<text x="${px(v)}" y="${h - bottom + 18}" text-anchor="middle">${number(v, last > 1000 ? 6 : 3)}</text>`;
  });
  const lines = shown.map(
    (o, i) =>
      `<polyline class="s${i}" points="${o.sweep.map((v, k) => `${px(grid[k]).toFixed(1)},${py(v).toFixed(1)}`).join(' ')}"/>`,
  );
  // End labels are moved apart where lines end close together; the legend carries the colors.
  const ends = shown
    .map((o) => ({ port: o.port, y: py(o.sweep[o.sweep.length - 1]) }))
    .sort((a, b) => a.y - b.y);
  // Down from the top, then up from the axis, so that no label reaches the numbers below it.
  ends.forEach((e, i) => i && (e.y = Math.max(e.y, ends[i - 1].y + 14)));
  ends.reduceRight((limit, e) => (e.y = Math.min(e.y, limit)) - 14, h - bottom);
  const labels = ends.map(
    (e) => `<text class="name" x="${w - right + 8}" y="${e.y + 4}">${escape(e.port)}</text>`,
  );
  const data = JSON.stringify({
    unit: axis.unit,
    grid: grid.map((v) => Number(v.toPrecision(8))),
    at: grid.map((v) => Number(px(v).toFixed(2))),
    ports: shown.map((o) => ({ port: o.port, sweep: o.sweep.map((v) => Number(v.toFixed(5))) })),
    width: w,
  }).replace(/</g, '\\u003c');
  return `<p class="legend">${shown.map((o, i) => `<span><i class="s${i}"></i>${escape(o.port)}</span>`).join('')}</p>
<div class="plot" id="${axis.id}"><svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${escape(axis.label)}">${rows.join('')}${columns.join('')}${lines.join('')}${labels.join('')}<text x="${(left + w - right) / 2}" y="${h - 4}" text-anchor="middle">${escape(axis.title)}</text><line class="axis cross" y1="${top}" y2="${h - bottom}" visibility="hidden"/></svg><div class="tip" hidden></div><script type="application/json">${data}</script></div>`;
}
/** Shows the values under the pointer, in every plot on the page. */
const POINTER = `<script>
for(const box of document.querySelectorAll('.plot')){const d=JSON.parse(box.querySelector('script').textContent),tip=box.querySelector('.tip'),cross=box.querySelector('.cross'),svg=cross.ownerSVGElement;
svg.addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect(),u=(e.clientX-r.left)*d.width/r.width,k=d.at.reduce((b,x,i)=>Math.abs(x-u)<Math.abs(d.at[b]-u)?i:b,0),x=d.at[k];
cross.setAttribute('x1',x);cross.setAttribute('x2',x);cross.setAttribute('visibility','visible');tip.replaceChildren();
const head=document.createElement('div');head.textContent=Number(d.grid[k].toPrecision(7))+' '+d.unit;tip.append(head);
d.ports.forEach((p,i)=>{const row=document.createElement('div'),key=document.createElement('i'),v=document.createElement('b'),t=document.createElement('span');key.className='s'+i;v.textContent=(100*p.sweep[k]).toFixed(1)+' %';t.textContent=' '+p.port;row.append(key,v,t);tip.append(row)});
tip.hidden=false;const left=x/d.width*r.width;tip.style.left=(left>r.width/2?left-tip.offsetWidth-12:left+12)+'px'});
svg.addEventListener('pointerleave',()=>{tip.hidden=true;cross.setAttribute('visibility','hidden')})}
</script>`;
function voltagePlots(curves: VoltageCurve[]): string {
  return curves
    .map((c, i) => {
      const series = c.output_ports.map((port, k) => ({ port, sweep: c.power.map((p) => p[k]) }));
      const axis = {
        id: `voltage-${i}`,
        title: 'Voltage (V)',
        unit: 'V',
        label: `Share of the light leaving each port against the voltage on ${c.instance}`,
      };
      return `<section><h2>Switching: light entering ${escape(c.input_port)} against the voltage on ${escape(c.instance)}</h2>${plot(series, c.voltage_v, axis)}<p class="note">Steady voltage, at ${c.wavelength_nm} nm.</p></section>`;
    })
    .join('');
}

export function reportHTML(
  s: RunSummary,
  grid: number[],
  layoutSVG?: string,
  error?: string | null,
) {
  const table = (rows: Fact[]) =>
    `<table>${rows.map((r) => `<tr><th scope="row">${escape(r.label)}</th><td>${escape(r.value)}</td></tr>`).join('')}</table>`;
  const colors = (list: string[]) =>
    list.map((c, i) => `.s${i}{stroke:${c};background:${c}}`).join('');
  const failed = s.checks.fail.length || error;
  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escape(s.title)}</title><style>
:root{color-scheme:light dark;--bg:#f9f9f9;--card:#fff;--ink:#191919;--soft:#666;--grid:#e7e7e7;--axis:#c2c2c2}
${colors(COLORS)}
@media(prefers-color-scheme:dark){:root{--bg:#0b0b0b;--card:#191919;--ink:#efefef;--soft:#9c9c9c;--grid:#303030;--axis:#474747}${colors(DARK)}}
body{margin:0 auto;max-width:960px;padding:24px 16px;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
section{background:var(--card);border-radius:8px;padding:16px 20px;margin:16px 0}h1{margin:0}h2{font-size:17px;margin:0 0 12px}
figure{margin:0 0 16px}figure svg{display:block;width:100%;height:auto}figcaption,.note{color:var(--soft);font-size:13px}
.caution{border-left:3px solid var(--axis);padding-left:12px;margin:8px 0}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:0 32px}table{border-collapse:collapse;width:100%}
th,td{padding:5px 0;border-bottom:1px solid var(--grid);text-align:left;font-weight:400}td{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
.plot{position:relative}.plot svg{display:block;width:100%;height:auto}.plot text{fill:var(--soft);font-size:12px}.plot .name{fill:var(--ink)}
polyline{fill:none;stroke-width:2;stroke-linejoin:round}.grid{stroke:var(--grid)}.axis{stroke:var(--axis)}
i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}.legend{margin:0 0 4px}.legend span{margin-right:16px}
.tip{position:absolute;top:8px;pointer-events:none;background:var(--card);border:1px solid var(--axis);border-radius:6px;padding:6px 10px;font-size:13px;white-space:nowrap}
</style></head><body>
<h1>${escape(s.title)}</h1>
<p class="note">${failed ? 'Not usable: something below failed.' : 'All checks that ran passed.'} Simulated, not measured.</p>
${(s.cautions ?? []).map((c) => `<p class="caution">${escape(c)}</p>`).join('')}
<section><h2>Design</h2>${layoutSVG ? drawing(layoutSVG) : '<p class="note">This design has no layout.</p>'}${table(s.design)}</section>
<section><h2>Simulation: light entering ${escape(s.input)}</h2>${plot(s.outputs, grid, { id: 'spectrum', title: 'Wavelength (nm)', unit: 'nm', label: 'Share of the light leaving each port against wavelength' })}
<div class="two"><div><h2>At ${s.wavelength_nm} nm</h2>${table(s.outputs.map((o) => ({ label: `leaves at ${o.port}`, value: percent(o.share) })))}</div>${s.results.length ? `<div><h2>Performance</h2>${table(s.results)}</div>` : ''}</div>
<p class="note">${escape(s.note ?? 'Steady state. Bandwidth is a separate analysis and is not part of a run.')}</p></section>
${voltagePlots(s.curves ?? [])}
<section><h2>Checks</h2>${table([
    { label: 'Pass', value: String(s.checks.pass) },
    { label: 'Fail', value: s.checks.fail.join(', ') || '0' },
    { label: 'Not run', value: String(s.checks.not_run.length) },
  ])}${s.checks.not_run.map((c) => `<p class="note">Not run: ${escape(c)}</p>`).join('')}${error ? `<p>${escape(error)}</p>` : ''}</section>
${POINTER}</body></html>
`;
}
