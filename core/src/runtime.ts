import {
  mkdir,
  writeFile,
  rename,
  readFile,
  readdir,
  appendFile,
  stat,
  realpath,
  lstat,
} from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import path from 'node:path';
import { z } from 'zod';
import { compile, backannotate, canonical, sha256, validateIR } from './compiler.js';
import { applyOperatingPoint, resolveVariables } from './tuning.js';
import {
  RunResultSchema,
  SimulationResultSchema,
  TuningResultSchema,
  VerificationReportSchema,
  VoltageCurveSchema,
  type EngineeringIR,
  type LayoutResult,
  type RunResult,
  type SimulationResult,
  type VerificationReport,
  type VoltageCurve,
} from './contracts.js';
import { PythonBackend, projectRoot, type ScientificBackend } from './backends.js';
import { reportHTML, summarize, summaryText, type RunSummary } from './report.js';
import { readJSON, verifyArtifacts, controlSettings, voltageDriven } from './verification.js';
export async function writeJSON(file: string, data: unknown) {
  await writeFile(`${file}.tmp`, JSON.stringify(data, null, 2) + '\n');
  await rename(`${file}.tmp`, file);
}
async function sourceHash() {
  const files: string[] = [];
  async function visit(dir: string) {
    for (const item of await readdir(path.join(projectRoot, dir), { withFileTypes: true })) {
      const p = path.join(dir, item.name);
      if (item.isDirectory() && item.name !== '__pycache__') await visit(p);
      else if (item.isFile() && /\.(ts|py)$/.test(item.name)) files.push(p);
    }
  }
  await visit('core/src');
  await visit('src/agentpic');
  return sha256(
    (
      await Promise.all(
        files.sort().map(async (f) => `${f}\n${await readFile(path.join(projectRoot, f), 'utf8')}`),
      )
    ).join('\n'),
  );
}
export async function provenance(backend: ScientificBackend, ir?: EngineeringIR) {
  let git_commit: string | null = null,
    git_dirty: boolean | null = null;
  try {
    git_commit = execFileSync('git', ['rev-parse', 'HEAD'], {
      cwd: projectRoot,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
    }).trim();
    git_dirty = !!execFileSync('git', ['status', '--porcelain'], {
      cwd: projectRoot,
      encoding: 'utf8',
    }).trim();
  } catch {}
  return {
    core: 'typescript',
    node: process.version,
    platform: process.platform,
    architecture: process.arch,
    python_packages: await backend.versions(),
    source_sha256: await sourceHash(),
    uv_lock_sha256: sha256(await readFile(path.join(projectRoot, 'uv.lock'))),
    pnpm_lock_sha256: sha256(await readFile(path.join(projectRoot, 'pnpm-lock.yaml'))),
    schema_sha256: sha256(await readFile(path.join(projectRoot, 'schemas/contracts.schema.json'))),
    ...(ir ? { pdk: ir.technology.name, pdk_sha256: sha256(canonical(ir.technology)) } : {}),
    git_commit,
    git_dirty,
  };
}
export class Runtime {
  readonly runsDir: string;
  constructor(
    runsDir = process.env.AGENTPIC_RUNS_DIR ?? 'runs',
    readonly backend: ScientificBackend = new PythonBackend(),
  ) {
    this.runsDir = path.resolve(runsDir);
  }
  async run(input: unknown): Promise<RunResult> {
    let ir: EngineeringIR = compile(input);
    const runID = `${ir.design_id}-${randomUUID().replaceAll('-', '').slice(0, 12)}`;
    const directory = path.join(this.runsDir, runID);
    await mkdir(directory, { recursive: true });
    const tasks = ir.workflow.map((task) => ({
      ...task,
      state: 'pending',
      elapsed_seconds: undefined as number | undefined,
      error: undefined as string | undefined,
    }));
    let layout: LayoutResult | undefined,
      simulation: SimulationResult | undefined,
      verification: VerificationReport | undefined,
      curves: VoltageCurve[] = [],
      error: string | null = null;
    const event = async (name: string, state: string, detail?: string, elapsed?: number) => {
      const task = tasks.find((t) => t.name === name)!;
      task.state = state;
      task.error = detail;
      task.elapsed_seconds = elapsed;
      await writeJSON(path.join(directory, 'workflow.json'), { tasks });
      await appendFile(
        path.join(directory, 'events.jsonl'),
        JSON.stringify({ task: name, state, time: new Date().toISOString(), error: detail }) + '\n',
      );
    };
    const handlers: Record<string, () => Promise<void>> = {
      compile: async () => {
        await writeJSON(path.join(directory, 'specification.json'), ir.specification);
        await writeJSON(path.join(directory, 'compiled_ir.json'), ir);
        await writeJSON(path.join(directory, 'engineering_ir.json'), ir);
        await writeJSON(path.join(directory, 'netlist.json'), ir.netlist);
        if (Object.keys(controlSettings(ir)).length)
          await writeJSON(path.join(directory, 'controls.json'), controlSettings(ir));
        if (ir.hierarchy) {
          await writeJSON(path.join(directory, 'hierarchy.json'), ir.hierarchy);
          await writeJSON(path.join(directory, 'instance-paths.json'), ir.instance_paths);
        }
      },
      layout: async () => {
        layout = await this.backend.layout(ir, directory);
        await writeJSON(path.join(directory, 'layout.json'), layout);
      },
      backannotate: async () => {
        ir = backannotate(ir, layout!);
        await writeJSON(path.join(directory, 'engineering_ir.json'), ir);
        await writeJSON(path.join(directory, 'netlist.json'), ir.netlist);
      },
      tune: async () => {
        await writeJSON(path.join(directory, 'pre-tuning-ir.json'), ir);
        if (!this.backend.optimize) throw new Error('Backend does not support target tuning');
        const result = await this.backend.optimize(ir, resolveVariables(ir));
        await writeJSON(path.join(directory, 'tuning.json'), result);
        ir = validateIR(applyOperatingPoint(ir, TuningResultSchema.parse(result).controls));
        await writeJSON(path.join(directory, 'engineering_ir.json'), ir);
        await writeJSON(path.join(directory, 'netlist.json'), ir.netlist);
        await writeJSON(path.join(directory, 'controls.json'), controlSettings(ir));
      },
      simulate: async () => {
        const result = await this.backend.simulate(ir);
        simulation = result;
        await writeJSON(path.join(directory, 'simulation.json'), result);
        if (voltageDriven(ir) && this.backend.voltageCurves) {
          curves = await this.backend.voltageCurves(ir);
          await writeJSON(path.join(directory, 'voltage_curves.json'), curves);
        }
        await writeFile(
          path.join(directory, 'spectrum.csv'),
          'wavelength_nm,output_port,input_port,real,imag,power\n' +
            result.wavelength_nm
              .flatMap((w, k) =>
                result.ports.flatMap((output, i) =>
                  result.ports.map((input, j) => {
                    const real = result.s_real[k][i][j],
                      imag = result.s_imag[k][i][j];
                    return `${w},${output},${input},${real},${imag},${real ** 2 + imag ** 2}`;
                  }),
                ),
              )
              .join('\n') +
            '\n',
        );
      },
      verify: async () => {
        verification = await verifyArtifacts(directory, this.backend);
        await writeJSON(path.join(directory, 'verification.json'), verification);
      },
      manifest: async () => {
        await writeJSON(
          path.join(directory, 'provenance.json'),
          await provenance(this.backend, ir),
        );
      },
    };
    while (tasks.some((t) => t.state === 'pending')) {
      const task = tasks.find(
        (t) =>
          t.state === 'pending' &&
          t.depends_on.every((d) => tasks.find((x) => x.name === d)?.state === 'completed'),
      );
      if (!task) throw new Error('No runnable task in validated workflow');
      const start = performance.now();
      await event(task.name, 'running');
      try {
        await handlers[task.name]();
        await event(task.name, 'completed', undefined, (performance.now() - start) / 1000);
      } catch (exc) {
        error = String(exc);
        await event(task.name, 'failed', error);
        for (const pending of tasks.filter((t) => t.state === 'pending'))
          await event(pending.name, 'blocked', `Upstream ${task.name} failed`);
        break;
      }
    }
    if (simulation)
      await writeFile(
        path.join(directory, 'report.html'),
        reportHTML(
          summarize(ir, simulation, verification, curves),
          simulation.wavelength_nm,
          layout && (await readFile(path.join(directory, 'layout.svg'), 'utf8')),
          error,
        ),
      );
    const artifacts: RunResult['artifacts'] = [];
    const media: Record<string, string> = {
      '.json': 'application/json',
      '.jsonl': 'application/x-ndjson',
      '.csv': 'text/csv',
      '.svg': 'image/svg+xml',
      '.html': 'text/html',
      '.gds': 'application/octet-stream',
    };
    for (const name of (await readdir(directory)).sort()) {
      const data = await readFile(path.join(directory, name));
      artifacts.push({
        name,
        sha256: sha256(data),
        size_bytes: data.length,
        media_type: media[path.extname(name)] ?? 'application/octet-stream',
      });
    }
    const result = RunResultSchema.parse({
      run_id: runID,
      design_id: ir.design_id,
      artifact_directory: directory,
      status: !error && verification?.status === 'passed_with_limitations' ? 'completed' : 'failed',
      verification_status: verification?.status ?? 'not_run',
      artifacts,
      error,
    });
    await writeJSON(path.join(directory, 'manifest.json'), {
      schema_version: '3.0',
      run_id: runID,
      design_id: ir.design_id,
      status: result.status,
      requested_outputs: ir.specification.outputs,
      artifacts,
      foundry_signoff: false,
    });
    await writeJSON(path.join(directory, 'run.json'), result);
    return result;
  }
  /** The design and its simulation, or null when the run stopped before simulating. */
  async facts(run: RunResult): Promise<RunSummary | null> {
    if (!run.artifacts.some((a) => a.name === 'report.html')) return null;
    const file = (name: string) => readJSON(path.join(run.artifact_directory, name));
    const verified = run.artifacts.some((a) => a.name === 'verification.json');
    return summarize(
      validateIR(await file('engineering_ir.json')),
      SimulationResultSchema.parse(await file('simulation.json')),
      verified ? VerificationReportSchema.parse(await file('verification.json')) : undefined,
      run.artifacts.some((a) => a.name === 'voltage_curves.json')
        ? z.array(VoltageCurveSchema).parse(await file('voltage_curves.json'))
        : [],
    );
  }
  /** The same in words. */
  async summary(run: RunResult): Promise<string | null> {
    const facts = await this.facts(run);
    return facts && summaryText(facts, run);
  }
  async directory(id: string) {
    if (!/^[0-9a-f]{16}-[0-9a-f]{12}$/.test(id)) throw new Error('Unknown run');
    const dir = path.join(this.runsDir, id);
    if ((await lstat(dir)).isSymbolicLink()) throw new Error('Unknown run');
    await stat(path.join(dir, 'run.json'));
    return dir;
  }
  async getRun(id: string) {
    return RunResultSchema.parse(await readJSON(path.join(await this.directory(id), 'run.json')));
  }
  async artifactPath(id: string, name: string) {
    const dir = await this.directory(id);
    const allowed = new Set((await this.getRun(id)).artifacts.map((a) => a.name));
    allowed.add('manifest.json');
    allowed.add('run.json');
    const file = path.join(dir, name);
    if (
      !allowed.has(name) ||
      path.basename(name) !== name ||
      path.dirname(await realpath(file)) !== (await realpath(dir))
    )
      throw new Error('Unknown artifact');
    return file;
  }
  async verifyRun(id: string) {
    const run = await this.getRun(id);
    return verifyArtifacts(await this.directory(id), this.backend, run.artifacts);
  }
}
