/** Earlier versions of a design: every run is kept, so any two can be compared and any restored. */
import { readdir, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { z } from 'zod';
import type { Fact, RunSummary } from './report.js';
import type { Runtime } from './runtime.js';
import { readJSON } from './verification.js';

export const VersionSchema = z.strictObject({
  run_id: z.string(),
  name: z.string(),
  time: z.string(),
  /** `stopped` left no result: it was interrupted, or is so old that it cannot still be running. */
  status: z.enum(['completed', 'failed', 'running', 'stopped']),
  /** The step a running design is at. */
  step: z.string().optional(),
});
export type Version = z.infer<typeof VersionSchema>;
const RUN = /^[0-9a-f]{16}-[0-9a-f]{12}$/;
/** No single step takes longer than this without writing to its run. */
const SILENT_MS = 15 * 60 * 1000;
const optional = async (file: string) => readJSON(file).catch(() => null);

async function version(runtime: Runtime, run_id: string, changed: number): Promise<Version | null> {
  const at = (name: string) => path.join(runtime.runsDir, run_id, name);
  const specification = (await optional(at('specification.json'))) as { name?: unknown } | null;
  if (!specification) return null;
  const entry = { run_id, name: String(specification.name), time: new Date(changed).toISOString() };
  const run = (await optional(at('run.json'))) as { status?: unknown } | null;
  if (run) return { ...entry, status: run.status === 'completed' ? 'completed' : 'failed' };
  if (Date.now() - changed > SILENT_MS) return { ...entry, status: 'stopped' };
  const workflow = (await optional(at('workflow.json'))) as {
    tasks?: { name: string; state: string }[];
  } | null;
  const step = workflow?.tasks?.find((t) => t.state === 'running')?.name;
  return { ...entry, status: 'running', ...(step && { step }) };
}
/** The newest versions first, of one design or of all. */
export async function history(runtime: Runtime, name?: string, limit = 20): Promise<Version[]> {
  const folders = await readdir(runtime.runsDir).catch(() => [] as string[]);
  const dated = await Promise.all(
    folders
      .filter((id) => RUN.test(id))
      .map(async (id) => ({
        id,
        changed: (await stat(path.join(runtime.runsDir, id)).catch(() => null))?.mtimeMs ?? 0,
      })),
  );
  dated.sort((a, b) => b.changed - a.changed);
  const found: Version[] = [];
  for (const { id, changed } of dated) {
    if (found.length >= limit) break;
    const entry = await version(runtime, id, changed);
    if (entry && (!name || entry.name === name)) found.push(entry);
  }
  return found;
}
const ChangeSchema = z.strictObject({
  what: z.string(),
  before: z.string().nullable(),
  after: z.string().nullable(),
});
type Change = z.infer<typeof ChangeSchema>;
export const RunComparisonSchema = z.strictObject({
  before: z.string(),
  after: z.string(),
  /** Settings that differ in the design files, by their place in the file. */
  design: z.array(ChangeSchema),
  /** Null when either run has no stored results to compare. */
  results: z.array(ChangeSchema).nullable(),
});
export type RunComparison = z.infer<typeof RunComparisonSchema>;
/** Every value of a design with its place; named items are found by name, not by position. */
function leaves(value: unknown, place = ''): Map<string, string> {
  if (value === null || typeof value !== 'object') return new Map([[place, JSON.stringify(value)]]);
  const entries = Array.isArray(value)
    ? value.map((v, i) => [typeof v?.name === 'string' ? v.name : String(i), v] as const)
    : Object.entries(value);
  if (!entries.length) return new Map([[place, Array.isArray(value) ? '[]' : '{}']]);
  return new Map(entries.flatMap(([key, v]) => [...leaves(v, place ? `${place}.${key}` : key)]));
}
function changes(before: Map<string, string>, after: Map<string, string>): Change[] {
  return [...new Set([...before.keys(), ...after.keys()])]
    .filter((key) => before.get(key) !== after.get(key))
    .map((what) => ({
      what,
      before: before.get(what) ?? null,
      after: after.get(what) ?? null,
    }));
}
export function resultFacts(summary: RunSummary): Map<string, string> {
  const light = summary.outputs.map((o): Fact => ({
    label: `leaves at ${o.port}`,
    value: `${(100 * o.share).toFixed(1)} %`,
  }));
  const checks = { label: 'checks failed', value: String(summary.checks.fail.length) };
  return new Map([...light, ...summary.results, checks].map((f) => [f.label, f.value]));
}
export async function compareRuns(
  runtime: Runtime,
  before: string,
  after: string,
): Promise<RunComparison> {
  const load = async (id: string) => {
    const specification = await readJSON(
      path.join(await runtime.directory(id), 'specification.json'),
    );
    const summary = await runtime.facts(await runtime.getRun(id));
    return {
      settings: leaves(specification),
      results: summary && resultFacts(summary),
    };
  };
  const [a, b] = await Promise.all([load(before), load(after)]);
  return {
    before,
    after,
    design: changes(a.settings, b.settings),
    results: a.results && b.results && changes(a.results, b.results),
  };
}
/** Write the design of an earlier run to a new file. It never replaces one. */
export async function restore(runtime: Runtime, run_id: string, file: string): Promise<void> {
  const specification = await readJSON(
    path.join(await runtime.directory(run_id), 'specification.json'),
  );
  await writeFile(file, JSON.stringify(specification, null, 2) + '\n', { flag: 'wx' });
}
export function historyText(versions: Version[]): string {
  if (!versions.length) return 'No designs have been run yet.';
  return versions
    .map((v) => {
      const time = v.time.slice(0, 16).replace('T', ' ');
      return `${v.run_id}  ${time} UTC  ${(v.step ? `${v.status}: ${v.step}` : v.status).padEnd(10)}  ${v.name}`;
    })
    .join('\n');
}
export function comparisonText(c: RunComparison): string {
  const rows = (list: Change[]) =>
    list.length
      ? list.map((x) => `  ${x.what}: ${x.before ?? '(absent)'} -> ${x.after ?? '(absent)'}`)
      : ['  no difference'];
  return [
    `${c.before} -> ${c.after}`,
    '',
    'Design',
    ...rows(c.design),
    '',
    'Simulation',
    ...(c.results ? rows(c.results) : ['  cannot be compared: a run has no stored results']),
  ].join('\n');
}
/** A page that lists the newest versions and reloads itself, to follow an agent at work. */
export function historyPage(versions: Version[]): string {
  const escape = (text: string) => text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const rows = versions.map((v) => {
    const link = (file: string, text: string) =>
      `<a href="/v1/runs/${v.run_id}/artifacts/${file}">${text}</a>`;
    const finished = v.status === 'completed' || v.status === 'failed';
    return `<tr><td>${escape(v.name)}</td><td>${escape(v.step ? `${v.status}: ${v.step}` : v.status)}</td><td>${v.time.slice(0, 19).replace('T', ' ')}</td><td>${finished ? link('report.html', 'report') : ''}</td><td><code>${v.run_id}</code></td></tr>`;
  });
  return `<!doctype html><html lang="en"><meta charset="utf-8"><meta http-equiv="refresh" content="3"><title>AgentPIC designs</title>
<style>:root{color-scheme:light dark}body{font:15px system-ui;max-width:60rem;margin:2rem auto;padding:0 1rem}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:.5rem;border-bottom:1px solid #8884}</style>
<h1>Designs</h1><p>Newest first. This page refreshes every 3 seconds.</p>
${rows.length ? `<table><tr><th>Design</th><th>Status</th><th>Time (UTC)</th><th></th><th>Run</th></tr>${rows.join('')}</table>` : '<p>No designs have been run yet.</p>'}</html>`;
}
