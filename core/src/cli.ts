import { PhysicsRuntime } from './physics/runtime.js';
import { readFile } from 'node:fs/promises';
import { compile, validateIR } from './compiler.js';
import { compileLineGoal, compileLineCandidates } from './line-goal.js';
import { compileShapeCandidates, compileShapeGoal } from './shape-goal.js';
import { checkShapeResult } from './shape-result.js';
import { compileTipGoal, judgeTipScan } from './fibre-tip.js';
import { layoutShape } from './shape-layout.js';
import { judgeStrategies } from './strategy-verdict.js';
import { flattenCircuit } from './hierarchy.js';
import { capabilityReport, missingCapabilities } from './capabilities.js';
import { Runtime } from './runtime.js';
import { createAPI } from './api.js';
import { explain } from './explain.js';
import { serveMCP } from './mcp.js';
import { simulateCircuit } from './verification.js';
import { compareRuns, comparisonText, history, historyText, restore } from './history.js';
import { z } from 'zod';
import { DesignSpecSchema } from './contracts.js';
const args = process.argv.slice(2),
  command = args[0];
const option = (name: string, fallback?: string) => {
  const i = args.indexOf(name);
  return i >= 0 ? args[i + 1] : fallback;
};
const runtime = new Runtime(option('--runs-dir'));
const print = (result: unknown) => console.log(JSON.stringify(result, null, 2));
try {
  if (command === 'physics') {
    const result = await new PhysicsRuntime(option('--runs-dir')).run(
      JSON.parse(await readFile(args[1], 'utf8')),
    );
    print(result);
    if (!['accepted', 'improved'].includes(result.status)) process.exitCode = 1;
  } else if (['compile', 'flatten', 'validate', 'design', 'simulate'].includes(command)) {
    const input = JSON.parse(await readFile(args[1], 'utf8'));
    if (command === 'compile') print(compile(input));
    else if (command === 'flatten') print(flattenCircuit(input));
    else if (command === 'validate') print(validateIR(input));
    else if (command === 'simulate') {
      const result = await simulateCircuit(input);
      print(result);
      if (result.verification.status === 'failed') process.exitCode = 1;
    } else {
      const result = await runtime.run(input);
      const summary = args.includes('--json') ? null : await runtime.summary(result);
      if (summary) console.log(summary);
      else print(result);
      if (result.status === 'failed') process.exitCode = 1;
    }
  } else if (command === 'history') {
    const name = args[1]?.startsWith('--') ? undefined : args[1];
    const versions = await history(runtime, name);
    if (args.includes('--json')) print(versions);
    else console.log(historyText(versions));
  } else if (command === 'diff' && args[2]) {
    const result = await compareRuns(runtime, args[1], args[2]);
    if (args.includes('--json')) print(result);
    else console.log(comparisonText(result));
  } else if (command === 'restore' && args[2]) {
    await restore(runtime, args[1], args[2]);
    console.log(`Wrote the design of ${args[1]} to ${args[2]}`);
  } else if (command === 'line-goal') {
    print(compileLineGoal(JSON.parse(await readFile(args[1], 'utf8'))));
  } else if (command === 'shape-goal') {
    print(compileShapeGoal(JSON.parse(await readFile(args[1], 'utf8'))));
  } else if (command === 'shape-result') {
    // The goal is a file; the finished search arrives on standard input.
    const goal = JSON.parse(await readFile(args[1], 'utf8'));
    let text = '';
    for await (const chunk of process.stdin) text += chunk;
    print(checkShapeResult(goal, JSON.parse(text)));
  } else if (command === 'fibre-tip-goal') {
    print(compileTipGoal(JSON.parse(await readFile(args[1], 'utf8'))));
  } else if (command === 'fibre-tip-result') {
    const goal = JSON.parse(await readFile(args[1], 'utf8'));
    let text = '';
    for await (const chunk of process.stdin) text += chunk;
    print(judgeTipScan(goal, JSON.parse(text)));
  } else if (command === 'shape-layout') {
    const [goal, result] = await Promise.all(
      [args[1], args[2]].map(async (file) => JSON.parse(await readFile(file, 'utf8'))),
    );
    const { text, ...run } = await layoutShape(goal, result, option('--runs-dir'));
    if (args.includes('--json')) print(run);
    else console.log(text);
    if (run.status === 'failed') process.exitCode = 1;
  } else if (command === 'strategy-verdict') {
    print(judgeStrategies(JSON.parse(await readFile(args[1], 'utf8'))));
  } else if (command === 'line-candidates' || command === 'shape-candidates') {
    // The goal is a file; candidates arrive on standard input, one batch per search round.
    const goal = JSON.parse(await readFile(args[1], 'utf8'));
    let text = '';
    for await (const chunk of process.stdin) text += chunk;
    const judge = command === 'line-candidates' ? compileLineCandidates : compileShapeCandidates;
    print(judge(goal, JSON.parse(text)));
  } else if (command === 'verify') {
    const result = await runtime.verifyRun(args[1]);
    print(result);
    if (result.status === 'failed') process.exitCode = 1;
  } else if (command === 'capabilities')
    print(args.includes('--missing') ? missingCapabilities() : capabilityReport());
  else if (command === 'schema') print(z.toJSONSchema(DesignSpecSchema, { io: 'input' }));
  else if (command === 'mcp') await serveMCP(runtime);
  else if (command === 'serve') {
    const port = Number(option('--port', '8000')),
      host = option('--host', '127.0.0.1');
    const server = createAPI(runtime);
    server.listen(port, host, () =>
      console.error(
        `AgentPIC HTTP listening on http://${host}:${(server.address() as { port: number }).port} (open it in a browser to follow the designs)`,
      ),
    );
  } else {
    console.error(
      'Usage: agentpic physics GOAL; compile|flatten|validate|simulate|design FILE; line-goal|line-candidates|shape-goal|shape-candidates GOAL; shape-result GOAL; shape-layout GOAL RESULT; fibre-tip-goal|fibre-tip-result GOAL; strategy-verdict ROUND; verify RUN_ID; history [NAME]; diff RUN_ID RUN_ID; restore RUN_ID NEW_FILE; serve; mcp; capabilities [--missing]; schema [--runs-dir DIR]; design prints a summary, or JSON with --json',
    );
    process.exitCode = command === '--help' ? 0 : 2;
  }
} catch (error) {
  // Programs get JSON; a person running a design gets sentences.
  if (command === 'design' && !args.includes('--json'))
    console.error(await explain(error, args[1]));
  else console.error(JSON.stringify({ status: 'error', error: String(error) }));
  process.exitCode = 2;
}
