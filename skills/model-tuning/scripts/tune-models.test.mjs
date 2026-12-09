import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const CLI = fileURLToPath(new URL('./tune-models.mjs', import.meta.url));
const NOW = Date.parse('2026-12-08T12:00:00Z');
const HOUR = 3_600_000;
const M = 60_000;
const iso = (offset) => new Date(NOW + offset).toISOString();
const SOL = (effort) => `codex/gpt-6.2-sol reasoningEffort=${effort} serviceTier=default`;
const NEON = 'antigravity/gemini-4-neon thought_level=high';
const NEON_MED = 'antigravity/gemini-4-neon thought_level=medium';
const HYDROGEN = 'antigravity/gemini-4-hydrogen thought_level=high';
const BASELINE = [
  '# pstack model configuration (T3)', '# defaults: 3', '',
  `feature, refactoring: ${SOL('medium')}`, `bug-fix: ${SOL('high')}`, `perf-issue: ${SOL('medium')}`,
  `hillclimb: ${HYDROGEN}`, `judgment and prose: ${NEON}`,
  `arena runners: ${NEON}, ${SOL('high')}`, `arena cross-judge pool: ${SOL('high')}, ${NEON}`,
  `swarm workers: ${HYDROGEN}`, `interrogate reviewers: ${NEON}, ${SOL('high')}`, 'session hook: off', '',
].join('\r\n');
const ALL_GEMINI = [
  '# pstack model configuration (T3)', '# defaults: 3', '',
  `feature, refactoring: ${HYDROGEN}`, `bug-fix: ${NEON}`, `perf-issue: ${NEON_MED}`,
  `hillclimb: ${HYDROGEN}`, `judgment and prose: ${NEON}`,
  `arena runners: ${NEON}, ${HYDROGEN}`, `arena cross-judge pool: ${NEON}`,
  `swarm workers: ${HYDROGEN}`, `interrogate reviewers: ${NEON}`, 'session hook: off', '',
].join('\r\n');
const BOOST = [
  '# pstack model configuration (T3)', '# defaults: 3', '',
  `feature, refactoring: ${SOL('high')}`, `bug-fix: ${SOL('xhigh')}`, `perf-issue: ${SOL('high')}`,
  `hillclimb: ${HYDROGEN}`, `judgment and prose: ${NEON}`,
  `arena runners: ${NEON}, ${SOL('high')}`, `arena cross-judge pool: ${SOL('high')}, ${NEON}`,
  `swarm workers: ${HYDROGEN}`, `interrogate reviewers: ${NEON}, ${SOL('high')}`, 'session hook: off', '',
].join('\r\n');
const PSTACK_PROMPT = 'Act as the implementation agent.\nRead C:\\plugin\\poteto-mode\\worker.md before anything else.';

function cache(id, options = {}) {
  const { short = 10, weekly = 45, shortLeft = 4 * HOUR, weeklyLeft = 84 * HOUR, age = 0 } = options;
  const codex = id === 'codex';
  return {
    instanceId: id, enabled: true, installed: true, status: 'ready',
    models: (codex ? ['gpt-6.2-sol'] : ['gemini-4-hydrogen', 'gemini-4-neon']).map((slug) => ({
      slug, capabilities: { optionDescriptors: [
        { id: codex ? 'reasoningEffort' : 'thought_level', options: ['low', 'medium', 'high', 'xhigh'].map((id) => ({ id })) },
        ...(codex ? [{ id: 'serviceTier', options: [{ id: 'default' }, { id: 'priority' }] }] : []),
      ] },
    })),
    usageLimits: { checkedAt: iso(-age), windows: [
      { id: codex ? 'primary' : 'gemini-5h', usedPercent: short, resetsAt: iso(shortLeft) },
      { id: codex ? 'secondary' : 'gemini-weekly', usedPercent: weekly, resetsAt: iso(weeklyLeft) },
      { id: '3p-5h', usedPercent: 100, resetsAt: iso(-HOUR) },
      { id: '3p-weekly', usedPercent: 100, resetsAt: iso(84 * HOUR) },
    ] },
  };
}

function fixture(t, { sheet = BASELINE, codex, agy, backup, dispatches = 2, database = true } = {}) {
  const root = fs.mkdtempSync(join(tmpdir(), 'pstack-tuner-test-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const caches = join(root, 'caches');
  const userdata = join(root, 'userdata');
  fs.mkdirSync(caches);
  fs.mkdirSync(userdata);
  const models = join(root, 'models.md');
  fs.writeFileSync(models, sheet);
  for (const [id, options] of [['codex', codex], ['antigravity', agy], ['antigravity_2', backup]]) {
    fs.writeFileSync(join(caches, `${id}.json`), JSON.stringify(cache(id, options)));
  }
  if (database) {
    const db = new DatabaseSync(join(userdata, 'statev2.sqlite'));
    db.exec(`CREATE TABLE orchestration_v2_projection_subagents (
      provider_instance_id TEXT, started_at TEXT, completed_at TEXT, origin TEXT, payload_json TEXT
    )`);
    const add = db.prepare('INSERT INTO orchestration_v2_projection_subagents VALUES (?, ?, ?, ?, ?)');
    const insert = ({ id = 'codex', origin = 'app_owned', createdBy = 'agent', prompt = PSTACK_PROMPT,
      start = -HOUR, end = -15 * M } = {}) => add.run(id, iso(start), end === null ? null : iso(end), origin,
      JSON.stringify({ model: id === 'codex' ? 'gpt-6.2-sol' : 'gemini-4-hydrogen', createdBy, prompt }));
    for (let i = 0; i < dispatches; i++) insert();
    insert({ start: -7 * HOUR });
    insert({ start: -25 * HOUR });
    insert({ start: M, end: null });
    insert({ origin: 'provider_native' });
    insert({ createdBy: 'user' });
    insert({ prompt: 'A non-pstack task that mentions t3-pstack.' });
    db.close();
  }
  const run = (...args) => {
    const child = spawnSync(process.execPath, [CLI, '--json', '--models', models,
      '--caches-dir', caches, '--now', iso(0), ...args], {
      encoding: 'utf8', env: { ...process.env, T3CODE_HOME: root, CODEX_HOME: join(root, 'codex') },
    });
    assert.ifError(child.error);
    assert.ok(child.stdout, child.stderr);
    return { status: child.status, ...JSON.parse(child.stdout) };
  };
  return { root, models, run };
}

test('scenario 0 refuses old, expired, and incomplete quota snapshots', (t) => {
  for (const codex of [{ age: 15 * M + 1 }, { shortLeft: 0 }, { weeklyLeft: 0 }, { age: -M }]) {
    const { run } = fixture(t, { codex });
    const report = run('--apply', '--ignore-stale');
    assert.equal(report.scenario, 0);
    assert.equal(report.diff, '');
    assert.equal(report.applied, null);
    assert.ok(report.inspection);
  }
  const { root, run } = fixture(t);
  fs.rmSync(join(root, 'caches', 'codex.json'));
  assert.equal(run().scenario, 0);
  assert.equal(run('--ignore-stale').inspection, undefined);
  assert.equal(fixture(t, { codex: { age: 15 * M } }).run().scenario, 9);
});

test('scenario 1 holds when the five-hour limit will reset within an hour', (t) => {
  const { run } = fixture(t, { codex: { short: 99, shortLeft: HOUR - 1 } });
  assert.equal(run().scenario, 1);
  assert.equal(run().diff, '');
});

test('scenario 3 switches completely to ALL_GEMINI at the critical short-window threshold with zero Codex left', (t) => {
  const report = fixture(t, { codex: { short: 90 } }).run();
  assert.equal(report.scenario, 3);
  assert.equal(report.target.mode, 'ALL_GEMINI');
  assert.match(report.diff, /^\+feature, refactoring: antigravity\/gemini-4-hydrogen thought_level=high/m);
  assert.match(report.diff, /^\+bug-fix: antigravity\/gemini-4-neon thought_level=high/m);
  assert.match(report.diff, /^\+perf-issue: antigravity\/gemini-4-neon thought_level=medium/m);
  assert.match(report.diff, /^\+arena runners: antigravity\/gemini-4-neon thought_level=high, antigravity\/gemini-4-hydrogen thought_level=high/m);
  assert.match(report.diff, /^\+arena cross-judge pool: antigravity\/gemini-4-neon thought_level=high/m);
  assert.match(report.diff, /^\+interrogate reviewers: antigravity\/gemini-4-neon thought_level=high/m);
  assert.doesNotMatch(report.diff, /^\+.*codex\//m);
  assert.equal(report.changes.length, 6);
  assert.ok(report.reminders.some((item) => item.includes('Neon') && item.includes('medium')));
  assert.ok(report.reminders.some((item) => item.includes('纯 Gemini 模式')));
});

test('scenario 4 switches to ALL_GEMINI on weekly pace or absolute use, respecting weekly reset proximity', (t) => {
  const pace = fixture(t, { codex: { weekly: 80 } }).run();
  assert.equal(pace.scenario, 4);
  assert.equal(pace.target.mode, 'ALL_GEMINI');
  assert.equal(pace.quotas.codex.weekly.paceExcess, 30);
  const absolute = fixture(t, { codex: { weekly: 85, weeklyLeft: 24 * HOUR } }).run();
  assert.equal(absolute.scenario, 4);
  assert.equal(absolute.target.mode, 'ALL_GEMINI');
  assert.equal(fixture(t, { codex: { weekly: 91, weeklyLeft: 11 * HOUR } }).run().diff, '');
});

test('scenario 5 boosts only when short quota and weekly pace have room', (t) => {
  const boost = fixture(t, { codex: { short: 35, weekly: 25 } }).run();
  assert.equal(boost.scenario, 5);
  assert.equal(boost.target.mode, 'BOOST');
  assert.match(boost.diff, /^\+bug-fix: .*reasoningEffort=xhigh/m);
  assert.match(boost.diff, /^\+feature, refactoring: .*reasoningEffort=high/m);
  assert.match(boost.diff, /^\+perf-issue: .*reasoningEffort=high/m);
  assert.doesNotMatch(boost.diff, /^\+arena runners:.*xhigh/m);
  const deep = fixture(t, { codex: { short: 35, weekly: 15 } }).run();
  assert.equal(deep.target.deepBoost, true);
  assert.match(deep.diff, /^\+arena runners:.*xhigh/m);
  assert.equal(fixture(t, { codex: { short: 36, weekly: 15 } }).run().diff, '');
});

test('scenario 7 recommends only a sufficiently distant 95% weekly limit for AG switch', (t) => {
  const advisory = fixture(t, { agy: { weekly: 95, weeklyLeft: 12 * HOUR } }).run();
  assert.equal(advisory.scenario, 7);
  assert.equal(advisory.switchTo, 'antigravity_2');
  assert.equal(advisory.target.agy, 'antigravity');
  assert.ok(advisory.reminders.some((item) => item.includes('在途子任务')));
  for (const agy of [{ short: 100 }, { weekly: 99, weeklyLeft: 12 * HOUR - 1 }, { weekly: 94.9 }]) {
    assert.equal(fixture(t, { agy }).run().switchTo, null);
  }
});

test('scenario 9 holds across deadbands and exits on fresh reset or exit thresholds', (t) => {
  const held = fixture(t, { sheet: ALL_GEMINI, codex: { short: 65, weekly: 55 } }).run();
  assert.equal(held.current.mode, 'ALL_GEMINI');
  assert.equal(held.scenario, 9);
  assert.equal(held.diff, '');
  const reset = fixture(t, { sheet: ALL_GEMINI, codex: { short: 0, weekly: 0, weeklyLeft: 168 * HOUR } }).run();
  assert.equal(reset.scenario, 9);
  assert.equal(reset.target.mode, 'BASELINE');
  assert.equal(fixture(t, { sheet: BOOST, codex: { short: 59, weekly: 40 } }).run().diff, '');
  assert.equal(fixture(t, { sheet: BOOST, codex: { short: 60, weekly: 40 } }).run().target.mode, 'BASELINE');
});

test('attribution distinguishes marked pstack dispatches from other callers and missing data', (t) => {
  const { run } = fixture(t, { codex: { short: 90 }, dispatches: 1 });
  const held = run();
  assert.equal(held.scenario, 'attribution');
  assert.equal(held.diff, '');
  assert.deepEqual(held.dispatch.last5h.codex, { total: 2, pstack: 1, models: { 'gpt-6.2-sol': 2 } });
  assert.equal(held.dispatch.last24h.codex.pstack, 2);
  assert.match(held.alerts.join('\n'), /ChatGPT/);
  assert.equal(run('--force-attribution').scenario, 3);
  assert.equal(fixture(t, { codex: { weekly: 80 }, dispatches: 1 }).run().scenario, 4);
  const missing = fixture(t, { codex: { short: 90 }, database: false }).run();
  assert.equal(missing.scenario, 'attribution');
  assert.equal(missing.dispatch.available, false);
  assert.match(missing.alerts.join('\n'), /遥测不可用/);
});

test('hard invariants reject mixed instances, single-family panels in mixed mode, and forbidden models/options', (t) => {
  for (const [sheet, message] of [
    [BASELINE.replace('antigravity/gemini-4-hydrogen', 'antigravity_2/gemini-4-hydrogen'), /只使用一个 Antigravity/],
    [BASELINE.replace(`arena runners: ${NEON}, ${SOL('high')}`, `arena runners: ${NEON}, ${HYDROGEN}`), /两个模型家族/],
    ...['gemini-4-carbon thought_level=high', 'gemini-4-hydrogen thought_level=low', 'gemini-4-hydrogen thought_level=xhigh']
      .map((target) => [BASELINE.replace(HYDROGEN, `antigravity/${target}`), /模型或档位限制/]),
    ...['gemini-4-neon thought_level=low', 'gemini-4-neon thought_level=xhigh', 'claude-opus-5-5 thought_level=high']
      .map((target) => [BASELINE.replace(NEON, `antigravity/${target}`), /模型或档位限制/]),
    ...['gpt-6.1-terra reasoningEffort=high serviceTier=default', 'gpt-6.2-astra reasoningEffort=high serviceTier=default',
      'gpt-6.2-sol reasoningEffort=low serviceTier=default', 'gpt-6.2-sol reasoningEffort=max serviceTier=default',
      'gpt-6.2-sol reasoningEffort=high serviceTier=priority']
      .map((target) => [BASELINE.replace(SOL('medium'), `codex/${target}`), /模型或档位限制/]),
  ]) {
    const { run, models } = fixture(t, { sheet });
    const report = run('--apply', '--switch-ag', 'antigravity_2');
    assert.equal(report.status, 1);
    assert.match(report.error, message);
    assert.equal(fs.readFileSync(models, 'utf8'), sheet);
  }
});

function installedValidator() {
  const t3 = join(process.env.T3CODE_HOME || join(homedir(), '.t3'), 'userdata', 'providers', 'antigravity');
  const cache = join(process.env.CODEX_HOME || join(homedir(), '.codex'), 'plugins', 'cache', 't3-pstack', 't3-pstack');
  for (const [root, suffix] of [[t3, ['config', 'plugins', 't3-pstack']], [cache, []]]) {
    if (!fs.existsSync(root)) continue;
    for (const dir of fs.readdirSync(root)) {
      const plugin = join(root, dir, ...suffix);
      const validator = join(plugin, 'skills', 'setup-pstack', 'scripts', 't3-sheet.mjs');
      if (fs.existsSync(validator) && fs.existsSync(join(plugin, 'models.json'))) return { plugin, validator };
    }
  }
  return null;
}

test('apply validates with upstream validator for both BOOST and ALL_GEMINI and atomically replaces real target', (t) => {
  const upstream = installedValidator();
  if (!upstream) { t.skip('requires an installed t3-pstack validator'); return; }
  const { root, models, run } = fixture(t);
  const plugin = join(root, 'userdata', 'providers', 'antigravity', 'fixture', 'config', 'plugins', 't3-pstack');
  const validator = join(plugin, 'skills', 'setup-pstack', 'scripts', 't3-sheet.mjs');
  fs.mkdirSync(dirname(validator), { recursive: true });
  fs.copyFileSync(upstream.validator, validator);
  fs.copyFileSync(join(upstream.plugin, 'models.json'), join(plugin, 'models.json'));

  const storage = join(root, 'real-target');
  fs.mkdirSync(storage);
  const target = join(storage, 'models.md');
  fs.renameSync(models, target);
  fs.writeFileSync(target, `\uFEFF${BASELINE}`);
  const alias = join(root, 'alias');
  fs.symlinkSync(storage, alias, process.platform === 'win32' ? 'junction' : 'dir');
  const modelArg = ['--models', join(alias, 'models.md')];
  const beforeNode = fs.statSync(target).ino;
  const badCatalog = join(root, 'rejecting-catalog.json');
  fs.writeFileSync(badCatalog, '{"providers":[]}');

  const rejectedBoost = run(...modelArg, '--apply', '--preset', 'BOOST', '--catalog', badCatalog);
  assert.equal(rejectedBoost.status, 1);
  assert.match(rejectedBoost.error, /官方校验失败/);

  const rejectedAllGemini = run(...modelArg, '--apply', '--preset', 'ALL_GEMINI', '--catalog', badCatalog);
  assert.equal(rejectedAllGemini.status, 1);
  assert.match(rejectedAllGemini.error, /官方校验失败/);
  assert.equal(fs.readFileSync(target, 'utf8'), `\uFEFF${BASELINE}`);
  assert.equal(fs.statSync(target).ino, beforeNode);

  const appliedAllGemini = run(...modelArg, '--apply', '--preset', 'ALL_GEMINI', '--switch-ag', 'antigravity_2');
  assert.equal(appliedAllGemini.status, 0, appliedAllGemini.error);
  assert.equal(appliedAllGemini.applied, fs.realpathSync(target));
  assert.ok(fs.lstatSync(alias).isSymbolicLink());
  assert.notEqual(fs.statSync(target).ino, beforeNode);
  assert.equal(fs.readFileSync(target, 'utf8'), `\uFEFF${ALL_GEMINI.replaceAll('antigravity/', 'antigravity_2/')}`);
  assert.deepEqual(fs.readdirSync(storage), ['models.md']);

  const appliedBoost = run(...modelArg, '--apply', '--preset', 'BOOST', '--switch-ag', 'antigravity');
  assert.equal(appliedBoost.status, 0, appliedBoost.error);
  assert.equal(fs.readFileSync(target, 'utf8'), `\uFEFF${BOOST}`);
});
