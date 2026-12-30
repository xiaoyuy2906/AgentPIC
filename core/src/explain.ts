/** Errors as sentences for the person who wrote or asked for the design. */
import { readFile } from 'node:fs/promises';
import { z } from 'zod';

/** `circuit.instances.1.length_um` with list positions replaced by the names found there. */
function place(input: unknown, path: PropertyKey[]): string {
  let at: any = input;
  const where = path
    .map((key) => {
      at = at?.[key];
      return typeof key === 'number' && typeof at?.name === 'string' ? `"${at.name}"` : String(key);
    })
    .join(' › ');
  return typeof at === 'number' || typeof at === 'string' ? `${where} (you gave ${at})` : where;
}
export async function explain(error: unknown, file?: string): Promise<string> {
  if (!file) return 'Refused: name a design file.';
  if ((error as { code?: string })?.code === 'ENOENT') return `Refused: there is no file ${file}.`;
  if (error instanceof SyntaxError) return `Refused: ${file} is not valid JSON. ${error.message}`;
  const head = `Refused before anything was simulated: ${file}`;
  if (!(error instanceof z.ZodError))
    return `${head}\n  ${error instanceof Error ? error.message : String(error)}`;
  const input: unknown = JSON.parse(await readFile(file, 'utf8'));
  return [head, ...error.issues.map((i) => `  ${place(input, i.path)}: ${i.message}`)].join('\n');
}
