import { spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import * as fs from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const CONFIG = Object.freeze({
  T_STALE_MINS: 15,
  T_MIN_5H_MINS: 60,
  T_MIN_WEEKLY_HOURS: 12,
  CODEX_S_ENTER: 75,
  CODEX_S_CRIT: 90,
  CODEX_S_EXIT: 55,
  CODEX_S_BOOST_MAX: 35,
  CODEX_S_BOOST_EXIT: 60,
  CODEX_W_EX_MILD: 15,
  CODEX_W_EX_HIGH: 30,
  CODEX_W_EX_EXIT: 0,
  CODEX_W_EX_BOOST: -25,
  CODEX_W_EX_DEEP_BOOST: -35,
  CODEX_W_ABS_OFFLOAD: 85,
  AGY_S_ENTER: 75,
  AGY_S_EXIT: 55,
  AGY_W_EX_ENTER: 15,
  AGY_W_EX_EXIT: 0,
  AGY_W_EX_SEVERE: 30,
  AGY_W_SWITCH_PCT: 95,
  AGY_W_SWITCH_MIN_HOURS: 12,
  N_MIN_CODEX_DISPATCH: 2,
  N_AGY_PARALLEL_HYDROGEN: 2,
});

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const WEEK_HOURS = 168;
const AGY = ['antigravity', 'antigravity_2'];
const [FEATURE, BUG, PERF, HILL, JUDGMENT, ARENA, JUDGES, SWARM, REVIEW] = [
  'feature, refactoring', 'bug-fix', 'perf-issue', 'hillclimb', 'judgment and prose',
  'arena runners', 'arena cross-judge pool', 'swarm workers', 'interrogate reviewers',
];
const PANELS = [ARENA, JUDGES, REVIEW];
const PRESETS = ['BASELINE', 'CODEX_TIGHT', 'CODEX_OFFLOAD', 'CODEX_BOOST'];
const NEON_REMINDER = '主控会话的 Neon 思考档位手动从 high 调为 medium。';
const SWITCH_CHECKLIST = [
  '暂停新派工，等待 swarm、hillclimb 和面板任务全部结束，确认两套实例均无在途子任务。',
  '确认备用实例已登录且 Gemini 配额可用，先演练整表切换，再用 --apply --switch-ag 应用。',
  '开启新会话回读路由，确认所有 Antigravity 席位都指向同一实例，再恢复派工。',
];

function roleTargets(state) {
  const { agy, codex, agyTight, agyWorkersMedium, deepBoost, offloadMedium } = state;
  const sol = (effort) => `codex/gpt-6.2-sol reasoningEffort=${effort} serviceTier=default`;
  const gemini = (model, effort) => `${agy}/gemini-4-${model} thought_level=${effort}`;
  const neon = gemini('neon', 'high');
  const panelSol = sol(codex === 'CODEX_BOOST' && deepBoost ? 'xhigh'
    : ['CODEX_TIGHT', 'CODEX_OFFLOAD'].includes(codex) ? 'medium' : 'high');
  const coding = {
    BASELINE: [sol('medium'), sol('high'), sol('medium')],
    CODEX_TIGHT: [sol('medium'), sol('medium'), sol('medium')],
    CODEX_OFFLOAD: [gemini('hydrogen', offloadMedium ? 'medium' : 'high'),
      offloadMedium ? gemini('neon', 'medium') : neon, gemini('neon', 'medium')],
    CODEX_BOOST: [sol('high'), sol('xhigh'), sol('high')],
  }[codex];
  const hydrogen = gemini('hydrogen', agyWorkersMedium ? 'medium' : 'high');
  return new Map([
    [FEATURE, coding[0]], [BUG, coding[1]], [PERF, coding[2]], [HILL, hydrogen],
    [JUDGMENT, gemini('neon', agyTight ? 'medium' : 'high')],
    [ARENA, `${neon}, ${panelSol}`], [JUDGES, `${panelSol}, ${neon}`],
    [SWARM, hydrogen], [REVIEW, `${neon}, ${panelSol}`],
  ]);
}

function parseSheet(markdown) {
  const rows = new Map();
  for (const line of markdown.replace(/^\uFEFF/, '').split(/\r?\n/)) {
    if (!line.trim() || line.startsWith('#')) continue;
    const match = /^([a-z][a-z ,-]*[a-z]): (\S(?:.*\S)?)$/.exec(line);
    if (!match) throw new Error(`模型表行格式有误（第 ${rows.size + 1} 条配置）。`);
    if (rows.has(match[1])) throw new Error(`模型表角色重复：${match[1]}`);
    rows.set(match[1], match[2]);
  }
  return rows;
}

function entries(value) {
  return [...value.matchAll(/(?:^|,\s*)([\w-]+)\/([\w./-]+)([^,]*)/g)].map((match) => ({
    provider: match[1], model: match[2], options: Object.fromEntries(
      [...match[3].matchAll(/\s+(\w+)=([\w.-]+)/g)].map((option) => [option[1], option[2]])),
  }));
}

function activeAgy(rows) {
  const instances = new Set([...rows.values()].flatMap(entries)
    .map(({ provider }) => provider).filter((provider) => AGY.includes(provider)));
  if (instances.size !== 1) throw new Error('模型表必须使用且只使用一个 Antigravity 实例。');
  return [...instances][0];
}

function inspectState(rows) {
  const agy = activeAgy(rows);
  const agyTight = rows.get(JUDGMENT) === `${agy}/gemini-4-neon thought_level=medium`;
  const agyWorkersMedium = [HILL, SWARM].every((key) =>
    rows.get(key) === `${agy}/gemini-4-hydrogen thought_level=medium`);
  const deepBoost = PANELS.every((key) => entries(rows.get(key) ?? '').some(
    ({ provider, options }) => provider === 'codex' && options.reasoningEffort === 'xhigh'));
  const offloadMedium = rows.get(FEATURE) === `${agy}/gemini-4-hydrogen thought_level=medium`;
  const state = { agy, agyTight, agyWorkersMedium, deepBoost, offloadMedium };
  const matches = (value, expected) => {
    const canonical = (text) => entries(text).map(({ provider, model, options }) =>
      JSON.stringify([provider, model, Object.entries(options).sort()]));
    return canonical(value).sort().join('\n') === canonical(expected).sort().join('\n');
  };
  const codex = PRESETS.find((preset) => [...roleTargets({ ...state, codex: preset })]
    .filter(([role]) => ![HILL, SWARM, JUDGMENT].includes(role))
    .every(([role, expected]) => matches(rows.get(role) ?? '', expected))) ?? 'CUSTOM';
  return { ...state, codex };
}

function renderSheet(markdown, target, switchOnly) {
  const replacements = switchOnly ? new Map() : roleTargets(target);
  const lines = markdown.split(/(?<=\n)/);
  for (const [index, line] of lines.entries()) {
    const match = /^(\uFEFF?)([a-z][a-z ,-]*[a-z]): (.+?)(\r?\n)?$/.exec(line);
    if (!match) continue;
    const [, bom, role, value, ending] = match;
    const replacement = replacements.get(role) ?? value.replace(
      /(^|,\s*)antigravity(?:_2)?\//g, (_, prefix) => `${prefix}${target.agy}/`);
    lines[index] = `${bom}${role}: ${replacement}${ending ?? ''}`;
    replacements.delete(role);
  }
  if (!replacements.size) return lines.join('');
  const eol = markdown.includes('\r\n') ? '\r\n' : '\n';
  const original = lines.join('');
  return original + (original.endsWith('\n') ? '' : eol)
    + [...replacements].map(([role, value]) => `${role}: ${value}${eol}`).join('');
}

function assertInvariants(markdown) {
  const rows = parseSheet(markdown);
  activeAgy(rows);
  for (const [role, value] of rows) {
    const targets = entries(value);
    for (const { provider, model, options } of targets) {
      const id = model.split('/').at(-1);
      const effort = options.reasoningEffort ?? options.thought_level;
      if (['gemini-4-carbon', 'gpt-6.1-terra', 'gpt-6.2-astra'].includes(id)
        || (id === 'gpt-6.2-sol' && effort === 'low')
        || (id === 'gemini-4-hydrogen' && !['medium', 'high'].includes(effort))
        || (id === 'gpt-6.2-sol' && !effort)
        || Object.entries(options).some(([key, option]) =>
          ['reasoningEffort', 'thought_level', 'effort'].includes(key)
          && !['low', 'medium', 'high', 'xhigh'].includes(option))
        || (provider === 'codex' && options.serviceTier !== 'default')) {
        throw new Error(`模型表违反模型或档位限制：${role}`);
      }
    }
    if (!PANELS.includes(role)) continue;
    const families = new Set(targets.map(({ model }) => {
      const id = model.split('/').at(-1);
      return /^claude-fable(?:-|$)/.test(id) ? 'claude-fable' : id.split('-')[0];
    }));
    if (families.size < 2 || !targets.some(({ provider, model }) =>
      provider === 'codex' && model === 'gpt-6.2-sol')) {
      throw new Error(`面板须保留 Codex Sol 和至少两个模型家族：${role}`);
    }
  }
  if (!PANELS.every((role) => rows.has(role))) throw new Error('模型表缺少必需的面板配置。');
}

function readQuota(cache, id, now) {
  const shortId = id === 'codex' ? 'primary' : 'gemini-5h';
  const weekId = id === 'codex' ? 'secondary' : 'gemini-weekly';
  const limits = cache?.usageLimits;
  const checkedAt = Date.parse(limits?.checkedAt);
  const readWindow = (windowId) => {
    const raw = Array.isArray(limits?.windows) && limits.windows.find((w) => w?.id === windowId);
    const reset = Date.parse(raw?.resetsAt);
    if (!Number.isFinite(reset) || !Number.isFinite(raw?.usedPercent)
      || raw.usedPercent < 0 || raw.usedPercent > 100) return null;
    return { used: raw.usedPercent, left: reset - now, resetsAt: raw.resetsAt };
  };
  const short = readWindow(shortId);
  const weekly = readWindow(weekId);
  if (weekly) weekly.paceExcess = weekly.used - (WEEK_HOURS - weekly.left / HOUR) / WEEK_HOURS * 100;
  const available = Boolean(short && weekly && Number.isFinite(checkedAt));
  const stale = !available || checkedAt > now || now - checkedAt > CONFIG.T_STALE_MINS * MINUTE
    || short.left <= 0 || weekly.left <= 0;
  return { short, weekly, available, stale, checkedAt: limits?.checkedAt ?? null };
}

async function readDispatches(dbPath, now) {
  let db;
  try {
    const { DatabaseSync } = await import('node:sqlite');
    db = new DatabaseSync(dbPath, { readOnly: true, timeout: 100 });
    const rows = db.prepare(`
      SELECT provider_instance_id AS provider, started_at AS start, completed_at AS end,
             json_extract(payload_json, '$.model') AS model,
             lower(substr(coalesce(json_extract(payload_json, '$.prompt'), ''), 1, 1024)) AS preamble
      FROM orchestration_v2_projection_subagents
      WHERE origin = 'app_owned' AND json_extract(payload_json, '$.createdBy') = 'agent'
        AND provider_instance_id IN ('codex', 'antigravity', 'antigravity_2')
        AND started_at <= ? AND (started_at >= ? OR completed_at >= ? OR completed_at IS NULL)
    `).all(new Date(now).toISOString(), new Date(now - 24 * HOUR).toISOString(),
      new Date(now - 5 * HOUR).toISOString());
    const summarize = (hours) => Object.fromEntries(['codex', ...AGY].map((provider) => {
      const since = now - hours * HOUR;
      const recent = rows.filter((row) => row.provider === provider && Date.parse(row.start) >= since);
      const models = Object.create(null);
      let pstack = 0;
      for (const row of recent) {
        const model = row.model || 'unknown';
        models[model] = (models[model] ?? 0) + 1;
        if (/poteto-mode[/\\]worker\.md[\x60'\"]?\s+before anything else\b/.test(row.preamble)) pstack++;
      }
      return [provider, { total: recent.length, pstack, models }];
    }));
    const hydrogenConcurrency = Object.fromEntries(AGY.map((provider) => {
      const since = now - 5 * HOUR;
      const events = rows.filter((row) => row.provider === provider && row.model === 'gemini-4-hydrogen')
        .flatMap((row) => {
          const start = Math.max(since, Date.parse(row.start));
          const end = Math.min(now, row.end ? Date.parse(row.end) : now);
          return start < end ? [[start, 1], [end, -1]] : [];
        }).sort(([at, delta], [otherAt, otherDelta]) => at - otherAt || delta - otherDelta);
      let concurrent = 0;
      let peak = 0;
      for (const [, delta] of events) {
        concurrent += delta;
        peak = Math.max(peak, concurrent);
      }
      return [provider, peak];
    }));
    return { source: 'statev2.sqlite', available: true, last5h: summarize(5), last24h: summarize(24), hydrogenConcurrency };
  } catch (error) {
    return { source: 'statev2.sqlite', available: false, error: error.code ?? error.message };
  } finally {
    db?.close();
  }
}

function chooseState(current, quotas, dispatch, flags) {
  const c = CONFIG;
  const codex = quotas.codex;
  const agy = quotas[current.agy];
  const reminders = [];
  const alerts = [];
  let switchTo = null;
  const result = (scenario, reason, target = current, change = false) => ({
    scenario, reason, target, change, switchTo, reminders, alerts,
  });
  if (!codex.stale && (codex.short.used === 100 || codex.weekly.used === 100)) {
    alerts.push('红色警报：Codex 配额已耗尽。面板仍保留 Sol 席位，派工前确认可用额度。');
  }
  if (!agy.stale && !codex.stale && agy.weekly.used >= c.AGY_W_SWITCH_PCT
    && agy.weekly.left >= c.AGY_W_SWITCH_MIN_HOURS * HOUR && !flags.inspectStale) {
    switchTo = AGY.find((id) => id !== current.agy);
    reminders.push(...SWITCH_CHECKLIST);
  }
  if (flags.preset || flags.switchAg) {
    const target = { ...current, agy: flags.switchAg ?? current.agy };
    if (flags.preset) Object.assign(target, {
      codex: flags.preset, agyTight: false, agyWorkersMedium: false, deepBoost: false, offloadMedium: false,
    });
    if (target.codex === 'CODEX_OFFLOAD') reminders.push(NEON_REMINDER);
    return result('manual', '按显式指定的配置生成候选。', target, true);
  }
  if ((codex.stale || agy.stale) && !flags.inspectStale) {
    return result(0, '活动配额缺失、过期或已到重置时间，等待新快照。');
  }

  const short = codex.short.used;
  const weekly = codex.weekly;
  const pace = weekly.paceExcess;
  const weeklyActionable = weekly.left >= c.T_MIN_WEEKLY_HOURS * HOUR;
  const shortEnter = short >= c.CODEX_S_ENTER;
  const weeklyEnter = weeklyActionable && (pace >= c.CODEX_W_EX_MILD || weekly.used >= c.CODEX_W_ABS_OFFLOAD);
  const exhausted = short === 100 || weekly.used === 100;
  const shortActionable = shortEnter && codex.short.left >= c.T_MIN_5H_MINS * MINUTE;
  const codexTight = shortActionable || weeklyEnter || exhausted;

  if (shortEnter && !shortActionable && !weeklyEnter && weekly.used < c.CODEX_W_ABS_OFFLOAD
    && pace < c.CODEX_W_EX_MILD) return result(1, 'Codex 5 小时配额即将重置，周配额健康。');
  const seenShort = dispatch.last5h?.codex.pstack ?? 0;
  const seenWeek = dispatch.last24h?.codex.pstack ?? 0;
  const attributable = ((shortActionable || short === 100) && seenShort >= c.N_MIN_CODEX_DISPATCH)
    || ((weeklyEnter || weekly.used === 100) && seenWeek >= c.N_MIN_CODEX_DISPATCH);
  if (codexTight && !attributable && !flags.forceAttribution) {
    alerts.push(dispatch.available
      ? '近期可识别的 pstack Codex 派工不足，配额也可能由 ChatGPT 网页或桌面端等入口消耗。'
      : '派工遥测不可用，无法确认 Codex 用量归属。');
    return result('attribution', '缺少足够的本机派工证据，维持模型表。');
  }

  const aPace = agy.weekly.paceExcess;
  const aWeeklyActionable = agy.weekly.left >= c.T_MIN_WEEKLY_HOURS * HOUR;
  const agyEnter = agy.short.used >= c.AGY_S_ENTER || (aWeeklyActionable && aPace >= c.AGY_W_EX_ENTER);
  const agyExit = agy.short.used <= c.AGY_S_EXIT && (!aWeeklyActionable || aPace <= c.AGY_W_EX_EXIT);
  const agyTight = agyEnter || (current.agyTight && !agyExit);
  const agyWorkersMedium = agyTight && (current.agyWorkersMedium
    || (aWeeklyActionable && aPace >= c.AGY_W_EX_SEVERE)
    || (dispatch.hydrogenConcurrency?.[current.agy] ?? 0) >= c.N_AGY_PARALLEL_HYDROGEN);
  const codexExit = short <= c.CODEX_S_EXIT && (!weeklyActionable || (pace <= c.CODEX_W_EX_EXIT
    && weekly.used < c.CODEX_W_ABS_OFFLOAD));
  const boostEnter = weeklyActionable && short <= c.CODEX_S_BOOST_MAX && pace <= c.CODEX_W_EX_BOOST;
  const boostHold = current.codex === 'CODEX_BOOST' && weeklyActionable
    && short < c.CODEX_S_BOOST_EXIT && pace < c.CODEX_W_EX_EXIT;

  let next = 'BASELINE';
  let scenario = 9;
  let reason = '当前配额没有触发新的档位。';
  if (codexTight && agyTight) {
    next = exhausted ? 'CODEX_OFFLOAD' : 'CODEX_TIGHT';
    scenario = 8;
    reason = '两侧配额均紧张。';
  } else if (exhausted || (shortActionable && short >= c.CODEX_S_CRIT)) {
    next = 'CODEX_OFFLOAD';
    scenario = 3;
    reason = 'Codex 配额耗尽或 5 小时使用率达到临界。';
  } else if (weeklyEnter && (pace >= c.CODEX_W_EX_HIGH || weekly.used >= c.CODEX_W_ABS_OFFLOAD)) {
    next = 'CODEX_OFFLOAD';
    scenario = 4;
    reason = 'Codex 周配额明显超前或达到卸载使用率。';
  } else if (codexTight) {
    next = current.codex === 'CODEX_OFFLOAD' ? 'CODEX_OFFLOAD' : 'CODEX_TIGHT';
    scenario = 2;
    reason = 'Codex 配额达到节流阈值。';
  } else if (agyTight) {
    next = ['CODEX_TIGHT', 'CODEX_OFFLOAD'].includes(current.codex) && !codexExit ? 'CODEX_TIGHT' : 'BASELINE';
    scenario = 6;
    reason = 'Antigravity 配额紧张，优先把可移回的编码任务交给 Codex。';
  } else if (boostEnter || boostHold) {
    next = 'CODEX_BOOST';
    scenario = boostEnter ? 5 : 9;
    reason = boostEnter ? 'Codex 周配额低于进度且 5 小时配额充足。' : 'Codex 提档状态处于回差区间。';
  } else if (!codexExit && ['CODEX_TIGHT', 'CODEX_OFFLOAD'].includes(current.codex)) {
    next = current.codex;
    reason = 'Codex 配额处于回差区间，保留当前档位。';
  } else if (!codexExit && current.codex === 'CUSTOM') {
    return result(9, 'Codex 配额处于回差区间，保留自定义模型表。');
  }
  const deepBoost = next === 'CODEX_BOOST' && pace <= c.CODEX_W_EX_DEEP_BOOST;
  if (switchTo && scenario !== 8) {
    scenario = 7;
    reason = '活动 Antigravity 周配额达到人工切换条件。';
  }
  if (agyTight || next === 'CODEX_OFFLOAD') reminders.push(NEON_REMINDER);
  const offloadMedium = next === 'CODEX_OFFLOAD' && (agyTight || (scenario === 9 && current.offloadMedium));
  const target = { agy: current.agy, codex: next, agyTight, agyWorkersMedium, deepBoost, offloadMedium };
  const change = Object.keys(target).some((key) => target[key] !== current[key]);
  if (scenario === 6 && !agyEnter && !change) {
    return result(9, 'Antigravity 配额处于回差区间，保留当前档位。');
  }
  if (scenario === 9 && change && next === 'BASELINE' && !agyTight) reason = '压力已越过退出阈值，恢复基线。';
  return result(scenario, reason, target, change);
}

function candidateDiff(before, after) {
  if (before === after) return '';
  const lines = (text) => text.match(/[^\n]*\n|[^\n]+$/g) ?? [];
  const oldLines = lines(before);
  const newLines = lines(after);
  let first = 0;
  while (first < Math.min(oldLines.length, newLines.length) && oldLines[first] === newLines[first]) first++;
  let sharedTail = 0;
  while (sharedTail < Math.min(oldLines.length, newLines.length) - first
    && oldLines.at(-1 - sharedTail) === newLines.at(-1 - sharedTail)) sharedTail++;
  const start = Math.max(0, first - 3);
  const oldEnd = oldLines.length - sharedTail;
  const newEnd = newLines.length - sharedTail;
  const contextEnd = Math.min(sharedTail, 3);
  const hunkRange = (count) => `${count ? start + 1 : start},${count}`;
  const prefix = (line, marker) => `${marker}${line.endsWith('\n') ? line : `${line}\n\\ No newline at end of file\n`}`;
  const changes = [];
  for (let index = first; index < Math.max(oldEnd, newEnd); index++) {
    const oldLine = index < oldEnd ? oldLines[index] : undefined;
    const newLine = index < newEnd ? newLines[index] : undefined;
    if (oldLine === newLine) changes.push(prefix(oldLine, ' '));
    else {
      if (oldLine !== undefined) changes.push(prefix(oldLine, '-'));
      if (newLine !== undefined) changes.push(prefix(newLine, '+'));
    }
  }
  return [
    '--- models.md\n', '+++ models.md (candidate)\n',
    `@@ -${hunkRange(oldEnd - start + contextEnd)} +${hunkRange(newEnd - start + contextEnd)} @@\n`,
    ...oldLines.slice(start, first).map((line) => prefix(line, ' ')),
    ...changes,
    ...oldLines.slice(oldEnd, oldEnd + contextEnd).map((line) => prefix(line, ' ')),
  ].join('');
}

function folders(path) {
  try {
    return fs.readdirSync(path, { withFileTypes: true })
      .filter((entry) => entry.isDirectory() || entry.isSymbolicLink()).map((entry) => entry.name);
  } catch (error) {
    if (['ENOENT', 'ENOTDIR', 'EPERM', 'EACCES'].includes(error.code)) return [];
    throw error;
  }
}

function validatorPath(t3Home) {
  const installedAgy = join(t3Home, 'userdata', 'providers', 'antigravity');
  const codexHome = process.env.CODEX_HOME || join(homedir(), '.codex');
  const cache = join(codexHome, 'plugins', 'cache', 't3-pstack', 't3-pstack');
  const pluginRoots = [
    ...folders(installedAgy).map((profile) => join(installedAgy, profile, 'config', 'plugins', 't3-pstack')),
    ...folders(cache).sort((a, b) => b.localeCompare(a, 'en', { numeric: true })).map((version) => join(cache, version)),
  ];
  const validator = pluginRoots.map((root) => join(root, 'skills', 'setup-pstack', 'scripts', 't3-sheet.mjs'))
    .find((path) => fs.existsSync(path) && fs.existsSync(join(dirname(path), '..', '..', '..', 'models.json')));
  if (!validator) throw new Error('找不到已安装的官方 t3-sheet.mjs 校验器。');
  return validator;
}

function cacheCatalog(cachesDir) {
  const providers = fs.readdirSync(cachesDir).filter((name) => name.endsWith('.json')).sort().flatMap((name) => {
    let cache;
    try {
      cache = JSON.parse(fs.readFileSync(join(cachesDir, name), 'utf8'));
    } catch {
      return [];
    }
    if (cache?.instanceId !== name.slice(0, -5) || !Array.isArray(cache.models)) return [];
    return [{
      providerInstanceId: cache.instanceId,
      canRunChildTask: cache.canRunChildTask ?? (cache.enabled && cache.installed && cache.status === 'ready'),
      canRunCrossProviderChildTask: cache.canRunCrossProviderChildTask,
      models: cache.models.filter((model) => typeof model?.slug === 'string').map((model) => ({
        id: model.slug,
        options: (model.capabilities?.optionDescriptors ?? []).map((option) => ({
          id: option.id,
          values: option.values ?? (option.type === 'boolean' ? [true, false]
            : (option.options ?? []).map(({ id }) => id)),
        })),
      })),
    }];
  });
  return { providers };
}

function applyCandidate({ path, realPath, original, candidate, t3Home, cachesDir, catalog }) {
  assertInvariants(candidate);
  const validator = validatorPath(t3Home);
  const scratch = fs.mkdtempSync(join(dirname(realPath), '.pstack-tune-'));
  const temporary = join(scratch, `${randomUUID()}.md`);
  try {
    if (!catalog) {
      catalog = join(scratch, 'catalog.json');
      fs.writeFileSync(catalog, JSON.stringify(cacheCatalog(cachesDir)), { flag: 'wx' });
    }
    const mode = fs.statSync(realPath).mode & 0o777;
    fs.writeFileSync(temporary, candidate, { flag: 'wx', mode, flush: true });
    if (process.platform !== 'win32') fs.chmodSync(temporary, mode);
    const checked = spawnSync(process.execPath, [validator, temporary, catalog], { encoding: 'utf8', timeout: 15_000 });
    if (checked.error || checked.status !== 0) {
      throw new Error(`官方校验失败：${checked.error?.message ?? `${checked.stdout ?? ''}${checked.stderr ?? ''}`.trim()}`);
    }
    if (fs.realpathSync(path) !== realPath || fs.readFileSync(realPath, 'utf8') !== original) {
      throw new Error('校验期间模型表已更改，请重新演练。');
    }
    fs.renameSync(temporary, realPath);
    return realPath;
  } finally {
    fs.rmSync(temporary, { force: true });
    fs.rmSync(join(scratch, 'catalog.json'), { force: true });
    fs.rmdirSync(scratch);
  }
}

function reportText(report) {
  const percent = (value) => value == null ? '缺失' : `${value.toFixed(1)}%`;
  const quotaText = (window) => window ? `${percent(window.used)}（余 ${(window.left / HOUR).toFixed(1)}h）` : '缺失';
  const stateText = (state) => state ? [state.codex, state.agy, state.agyTight && 'AGY_TIGHT',
    state.agyWorkersMedium && 'Hydrogen medium', state.deepBoost && '面板 Sol xhigh',
    state.offloadMedium && '卸载编码 medium'].filter(Boolean).join(' + ') : '未知';
  const lines = ['提供方 | 5 小时 | 周配额 | 周用量超进度（百分点） | 缓存'];
  for (const [provider, quota] of Object.entries(report.quotas)) {
    lines.push(`${provider} | ${quotaText(quota.short)} | ${quotaText(quota.weekly)} | ${quota.weekly?.paceExcess.toFixed(1) ?? '缺失'} | ${quota.stale ? '过期或缺失' : '有效'}`);
  }
  if (report.dispatch.available) {
    const { last5h, last24h, hydrogenConcurrency } = report.dispatch;
    lines.push('近 5 小时 / 24 小时派工（T3 agent 发起）');
    for (const provider of Object.keys(report.quotas)) {
      lines.push(`  ${provider} ${last5h[provider].total} / ${last24h[provider].total}`
        + (provider === 'codex' ? `，识别为 pstack ${last5h[provider].pstack} / ${last24h[provider].pstack}`
          : `，近 5 小时 Hydrogen 峰值并发 ${hydrogenConcurrency[provider]}`));
    }
  } else {
    lines.push(`派工遥测不可用（${report.dispatch.error}）。`);
  }
  lines.push(`当前 ${stateText(report.current)} → 目标 ${stateText(report.target)}`);
  if (report.reason) lines.push(`场景 ${report.scenario}。${report.reason}`);
  if (report.inspection) lines.push(`忽略过期仅供演练。场景 ${report.inspection.scenario}，模拟目标 ${stateText(report.inspection.target)}。`);
  if (report.switchTo) lines.push(`建议人工切换到 ${report.switchTo}。`);
  lines.push(...report.alerts, ...report.reminders);
  if (report.diff) lines.push(report.diff.trimEnd());
  else if (report.current && !report.error) lines.push('模型表无差异。');
  if (report.applied) lines.push(`已通过官方校验并原子更新 ${report.applied}`);
  if (report.error) lines.push(`错误：${report.error}`);
  return lines.join('\n');
}

export async function main(args = process.argv.slice(2)) {
  const { values } = parseArgs({ args, options: {
    'dry-run': { type: 'boolean' }, apply: { type: 'boolean' }, json: { type: 'boolean' },
    models: { type: 'string' }, 'caches-dir': { type: 'string' }, catalog: { type: 'string' },
    preset: { type: 'string' }, 'switch-ag': { type: 'string' }, now: { type: 'string' },
    'ignore-stale': { type: 'boolean' }, 'force-attribution': { type: 'boolean' },
  } });
  if (values.apply && values['dry-run']) throw new Error('--apply 与 --dry-run 只能选一项。');
  if (values.preset !== undefined && !PRESETS.includes(values.preset)) {
    throw new Error(`--preset 必须是 ${PRESETS.join('、')} 之一。`);
  }
  if (values['switch-ag'] !== undefined && !AGY.includes(values['switch-ag'])) {
    throw new Error('--switch-ag 必须是 antigravity 或 antigravity_2。');
  }
  const now = values.now === undefined ? Date.now() : Date.parse(values.now);
  if (!Number.isFinite(now) || (values.now !== undefined
    && !/^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)$/.test(values.now))) {
    throw new Error('--now 须为带时区的 ISO 时间。');
  }
  const t3Home = process.env.T3CODE_HOME || join(homedir(), '.t3');
  const cachesDir = resolve(values['caches-dir'] ?? join(t3Home, 'caches'));
  const path = resolve(values.models ?? join(process.env.XDG_CONFIG_HOME || join(homedir(), '.config'), 't3-pstack', 'models.md'));
  const ids = ['codex', ...AGY];
  const quotas = Object.fromEntries(ids.map((id) => {
    let cache;
    try {
      cache = JSON.parse(fs.readFileSync(join(cachesDir, `${id}.json`), 'utf8'));
    } catch {
    }
    return [id, readQuota(cache, id, now)];
  }));
  const dispatch = await readDispatches(join(dirname(cachesDir), 'userdata', 'statev2.sqlite'), now);
  const report = {
    now: new Date(now).toISOString(), path, quotas, dispatch, current: null, target: null,
    alerts: [], reminders: [], diff: '', applied: null,
  };
  try {
    const realPath = fs.realpathSync(path);
    const original = fs.readFileSync(realPath, 'utf8');
    report.current = inspectState(parseSheet(original));
    const flags = { preset: values.preset, switchAg: values['switch-ag'], forceAttribution: values['force-attribution'] };
    const decision = chooseState(report.current, quotas, dispatch, flags);
    Object.assign(report, decision);
    if (decision.scenario === 0 && values['ignore-stale'] && quotas.codex.available && quotas[report.current.agy].available) {
      report.inspection = chooseState(report.current, quotas, dispatch, { ...flags, inspectStale: true });
    }
    if (decision.change) {
      const candidate = renderSheet(original, decision.target, flags.switchAg && !flags.preset);
      assertInvariants(candidate);
      report.diff = candidateDiff(original, candidate);
      if (values.apply && report.diff) {
        report.applied = applyCandidate({ path, realPath, original, candidate, t3Home, cachesDir, catalog: values.catalog });
      }
    }
  } catch (error) {
    report.error = error.message;
  }
  console.log(values.json ? JSON.stringify(report, null, 2) : reportText(report));
  return report.error ? 1 : 0;
}

if (process.argv[1] && fs.realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().then((status) => { process.exitCode = status; }).catch((error) => {
    if (process.argv.includes('--json')) console.log(JSON.stringify({ error: error.message }));
    else console.error(`错误：${error.message}`);
    process.exitCode = 1;
  });
}
