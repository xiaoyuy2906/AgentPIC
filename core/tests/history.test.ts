import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, readFile, utimes, writeFile } from 'node:fs/promises';
import path from 'node:path';
import type { AddressInfo } from 'node:net';
import { createAPI } from '../src/api.js';
import { compareRuns, history, historyPage, restore } from '../src/history.js';
import { projectRoot } from '../src/backends.js';
import { json, tempRuntime } from './helpers.js';

test('two versions of a design can be listed, compared and restored', async () => {
  const { root, runtime } = await tempRuntime('history');
  assert.deepEqual(await history(runtime), []);
  const design = await json(path.join(projectRoot, 'designs/coupler.json'));
  const first = await runtime.run({ ...design, name: 'mine' });
  const second = await runtime.run({ ...design, name: 'mine', wavelength_nm: 1540 });
  const listed = await history(runtime, 'mine');
  assert.deepEqual(new Set(listed.map((v) => v.run_id)), new Set([first.run_id, second.run_id]));
  assert.deepEqual(await history(runtime, 'other'), []);

  const changed = await compareRuns(runtime, first.run_id, second.run_id);
  assert.deepEqual(changed.design, [{ what: 'wavelength_nm', before: '1550', after: '1540' }]);
  assert.ok(changed.results!.length, 'another wavelength splits the light differently');
  const same = await compareRuns(runtime, first.run_id, first.run_id);
  assert.deepEqual([same.design, same.results], [[], []]);

  const stored = path.join(root, second.run_id, 'run.json');
  const kept = await readFile(stored, 'utf8');
  await writeFile(stored, JSON.stringify({ ...second, artifacts: [] }));
  assert.equal((await compareRuns(runtime, first.run_id, second.run_id)).results, null);
  await writeFile(stored, kept);

  const file = path.join(root, 'restored.json');
  await restore(runtime, first.run_id, file);
  const again = await runtime.run(await json(file));
  assert.equal(again.design_id, first.design_id);
  const before = await readFile(file, 'utf8');
  await assert.rejects(restore(runtime, second.run_id, file), /EEXIST/);
  assert.equal(await readFile(file, 'utf8'), before);
  await assert.rejects(restore(runtime, '../elsewhere', path.join(root, 'x.json')), /Unknown run/);

  const server = createAPI(runtime);
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done));
  try {
    const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
    assert.match(await (await fetch(url)).text(), new RegExp(first.run_id));
    const report = await fetch(`${url}/v1/runs/${first.run_id}/artifacts/report.html`);
    assert.match(report.headers.get('content-type')!, /text\/html/);
  } finally {
    server.close();
  }
});
test('an unfinished run shows its step, and counts as stopped once it has been silent', async () => {
  const { root, runtime } = await tempRuntime('unfinished');
  const directory = path.join(root, `${'a'.repeat(16)}-${'b'.repeat(12)}`);
  await mkdir(directory);
  await writeFile(path.join(directory, 'specification.json'), '{"name":"<b>half</b>"}');
  await writeFile(
    path.join(directory, 'workflow.json'),
    '{"tasks":[{"name":"compile","state":"completed"},{"name":"simulate","state":"running"}]}',
  );
  const [running] = await history(runtime);
  assert.deepEqual([running.status, running.step], ['running', 'simulate']);
  assert.ok(!historyPage([running]).includes('<b>half'));
  const old = new Date(Date.now() - 3600_000);
  await utimes(directory, old, old);
  assert.equal((await history(runtime))[0].status, 'stopped');
});
