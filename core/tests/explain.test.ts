import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { compile } from '../src/compiler.js';
import { explain } from '../src/explain.js';
import { projectRoot } from '../src/paths.js';

const refusal = async (text: string) => {
  const folder = await mkdtemp(path.join(tmpdir(), 'agentpic-'));
  const file = path.join(folder, 'mine.json');
  try {
    await writeFile(file, text);
    try {
      compile(JSON.parse(text));
    } catch (error) {
      return await explain(error, file);
    }
    throw new Error('not refused');
  } finally {
    await rm(folder, { recursive: true });
  }
};
test('a refused design names the part and the reason in a sentence', async () => {
  const design = JSON.parse(await readFile(path.join(projectRoot, 'designs/mzm.json'), 'utf8'));
  for (const i of design.circuit.instances) if (i.length_um) i.length_um = -5;
  const text = await refusal(JSON.stringify(design));
  assert.match(text, /"line" › length_um \(you gave -5\): .*>0/);
  assert.ok(!text.includes('{'));
  assert.match(await refusal('{"name": '), /not valid JSON/);
});
test('a missing file is named', async () => {
  const error = await readFile('/nowhere/x.json').catch((e: unknown) => e);
  assert.equal(await explain(error, 'x.json'), 'Refused: there is no file x.json.');
});
