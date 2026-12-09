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
  CODEX_S_CRIT: 90,
  CODEX_S_EXIT: 55,
  CODEX_S_BOOST_MAX: 35,
  CODEX_S_BOOST_EXIT: 60,
  CODEX_W_EX_HIGH: 30,
  CODEX_W_EX_EXIT: 0,
  CODEX_W_EX_BOOST: -25,
  CODEX_W_EX_DEEP_BOOST: -35,
  CODEX_W_ABS_OFFLOAD: 85,
  AGY_W_SWITCH_PCT: 95,
  AGY_W_SWITCH_MIN_HOURS: 12,
  N_MIN_CODEX_DISPATCH: 2,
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
const PRESETS = ['BASELINE', 'ALL_GEMINI', 'BOOST'];
const NEON_REMINDER = '主控会话的 Neon 思考档位建议手动调为 medium，省约一半共享池。';
const ALL_GEMINI_REMINDER = '当前为纯 Gemini 模式（零 Codex）；Arena 跨厂裁判会自动跳过，待 Codex 重置后恢复。';
const SWITCH_CHECKLIST = [
  '暂停新派工，等待 swarm、hillclimb 和面板任务全部结束，确认两套实例均无在途子任务。',
  '确认备用实例已登录且 Gemini 配额可用，先演练整表切换，再用 --apply --switch-ag 应用。',
  '开启新会话回读路由，确认所有 Antigravity 席位都指向同一实例，再恢复派工。',
];
const PANEL_FAMILY_WARNING = /^(arena runners|arena cross-judge pool|interrogate reviewers): a panel needs at least two model families among its targets\b/;

function roleTargets(state) {
  const { agy, mode, deepBoost } = state;
  const sol = (effort) => `codex/gpt-6.2-sol reasoningEffort=${effort} serviceTier=default`;
  const gemini = (model, effort) => `${agy}/gemini-4-${model} thought_level=${effort}`;
  const neonHigh = gemini('neon', 'high');
  const hydrogenHigh = gemini('hydrogen', 'high');

  if (mode === 'ALL_GEMINI') {
    return new Map([
      [FEATURE, hydrogenHigh],
      [BUG, neonHigh],
      [PERF, gemini('neon', 'medium')],
      [HILL, hydrogenHigh],
      [JUDGMENT, neonHigh],
      [ARENA, `${neonHigh}, ${hydrogenHigh}`],
      [JUDGES, neonHigh],
      [SWARM, hydrogenHigh],
      [REVIEW, neonHigh],
    ]);
  }

  const panelSol = sol(mode === 'BOOST' && deepBoost ? 'xhigh' : 'high');
  const coding = mode === 'BOOST'
    ? [sol('high'), sol('xhigh'), sol('high')]
    : [sol('medium'), sol('high'), sol('medium')];

  return new Map([
    [FEATURE, coding[0]],
    [BUG, coding[1]],
    [PERF, coding[2]],
    [HILL, hydrogenHigh],
    [JUDGMENT, neonHigh],
    [ARENA, `${neonHigh}, ${panelSol}`],
    [JUDGES, `${panelSol}, ${neonHigh}`],
    [SWARM, hydrogenHigh],
    [REVIEW, `${neonHigh}, ${panelSol}`],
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
    provider: match[1],
    model: match[2],
    options: Object.fromEntries(
      [...match[3].matchAll(/\s+(\w+)=([\w.-]+)/g)].map((option) => [option[1], option[2]]),
    ),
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
  const deepBoost = PANELS.every((key) => entries(rows.get(key) ?? '').some(
    ({ provider, options }) => provider === 'codex' && options.reasoningEffort === 'xhigh',
  ));
  const matches = (value, expected) => {
    const canonical = (text) => entries(text).map(({ provider, model, options }) =>
      JSON.stringify([provider, model, Object.entries(options).sort()]));
    return canonical(value).sort().join('\n') === canonical(expected).sort().join('\n');
  };
  const mode = PRESETS.find((preset) => [...roleTargets({ agy, mode: preset, deepBoost })]
    .every(([role, expected]) => matches(rows.get(role) ?? '', expected))) ?? 'CUSTOM';
  return { agy, mode, deepBoost: mode === 'BOOST' ? deepBoost : false };
}

function renderSheet(markdown, target, switchOnly) {
  const replacements = switchOnly ? new Map() : roleTargets(target);
  const lines = markdown.split(/(?<=\n)/);
  for (const [index, line] of lines.entries()) {
    const match = /^(\uFEFF?)([a-z][a-z ,-]*[a-z]): (.+?)(\r?\n)?$/.exec(line);
    if (!match) continue;
    const [, bom, role, value, ending] = match;
    const replacement = replacements.get(role) ?? value.replace(
      /(^|,\s*)antigravity(?:_2)?\//g, (_, prefix) => `${prefix}${target.agy}/`,
    );
    lines[index] = `${bom}${role}: ${replacement}${ending ?? ''}`;
    replacements.delete(role);
  }
  if (!replacements.size) return lines.join('');
  const eol = markdown.includes('\r\n') ? '\r\n' : '\n';
  const original = lines.join('');
  return original + (original.endsWith('\n') ? '' : eol)
    + [...replacements].map(([role, value]) => `${role}: ${value}${eol}`).join('');
}

function assertInvariants(markdown, mode = null) {
  const rows = parseSheet(markdown);
  activeAgy(rows);
  const allTargets = [...rows.values()].flatMap(entries);
  const isAllGemini = mode === 'ALL_GEMINI' || !allTargets.some(({ provider }) => provider === 'codex');

  for (const [role, value] of rows) {
    const targets = entries(value);
    for (const { provider, model, options } of targets) {
      const id = model.split('/').at(-1);
      const effort = options.reasoningEffort ?? options.thought_level;
      if (['gemini-4-carbon', 'gpt-6.1-terra', 'gpt-6.2-astra'].includes(id)
        || id.startsWith('claude-')
        || (id === 'gpt-6.2-sol' && (!effort || !['medium', 'high', 'xhigh'].includes(effort)))
        || (id === 'gemini-4-hydrogen' && !['medium', 'high'].includes(effort))
        || (id === 'gemini-4-neon' && !['medium', 'high'].includes(effort))
        || Object.entries(options).some(([key, option]) =>
          ['reasoningEffort', 'thought_level', 'effort'].includes(key)
          && !['low', 'medium', 'high', 'xhigh'].includes(option))
        || (provider === 'codex' && options.serviceTier !== 'default')) {
        throw new Error(`模型表违反模型或档位限制：${role}`);
      }
      if (mode === 'ALL_GEMINI' && provider === 'codex') {
        throw new Error(`纯 Gemini 模式下不允许保留 Codex：${role}`);
      }
    }
    if (!PANELS.includes(role) || isAllGemini) continue;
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

  if (!agy.stale && !codex.stale && agy.weekly.used >= c.AGY_W_SWITCH_PCT
    && agy.weekly.left >= c.AGY_W_SWITCH_MIN_HOURS * HOUR && !flags.inspectStale) {
    switchTo = AGY.find((id) => id !== current.agy);
    reminders.push(...SWITCH_CHECKLIST);
  }
  if (flags.preset || flags.switchAg) {
    const target = {
      agy: flags.switchAg ?? current.agy,
      mode: flags.preset ?? current.mode,
      deepBoost: flags.preset ? false : current.deepBoost,
    };
    if (target.mode === 'ALL_GEMINI') reminders.push(NEON_REMINDER, ALL_GEMINI_REMINDER);
    return result('manual', '按显式指定的配置生成候选。', target, true);
  }
  if ((codex.stale || agy.stale) && !flags.inspectStale) {
    return result(0, '活动配额缺失、过期或已到重置时间，等待新快照。');
  }

  const short = codex.short.used;
  const weekly = codex.weekly;
  const pace = weekly.paceExcess;
  const weeklyActionable = weekly.left >= c.T_MIN_WEEKLY_HOURS * HOUR;
  const shortCrit = short >= c.CODEX_S_CRIT;
  const shortActionable = shortCrit && codex.short.left >= c.T_MIN_5H_MINS * MINUTE;
  const weeklyCrit = weeklyActionable && (pace >= c.CODEX_W_EX_HIGH || weekly.used >= c.CODEX_W_ABS_OFFLOAD);
  const exhausted = short === 100 || weekly.used === 100;
  const wantOffload = shortActionable || weeklyCrit || exhausted;

  if (shortCrit && !shortActionable && !weeklyCrit && !exhausted) {
    return result(1, 'Codex 5 小时配额即将重置，周配额健康，暂不切换。');
  }

  const seenShort = dispatch.last5h?.codex.pstack ?? 0;
  const seenWeek = dispatch.last24h?.codex.pstack ?? 0;
  const attributable = ((shortActionable || short === 100) && seenShort >= c.N_MIN_CODEX_DISPATCH)
    || ((weeklyCrit || weekly.used === 100) && seenWeek >= c.N_MIN_CODEX_DISPATCH);
  if (wantOffload && !attributable && !flags.forceAttribution) {
    alerts.push(dispatch.available
      ? '近期可识别的 pstack Codex 派工不足，配额也可能由 ChatGPT 网页或桌面端等入口消耗。'
      : '派工遥测不可用，无法确认 Codex 用量归属。');
    return result('attribution', '缺少足够的本机派工证据，维持模型表（如需强制撤出可加 --force-attribution）。');
  }

  const codexExit = short <= c.CODEX_S_EXIT
    && (!weeklyActionable || (pace <= c.CODEX_W_EX_EXIT && weekly.used < c.CODEX_W_ABS_OFFLOAD));
  const boostEnter = weeklyActionable && short <= c.CODEX_S_BOOST_MAX && pace <= c.CODEX_W_EX_BOOST;
  const boostHold = current.mode === 'BOOST' && weeklyActionable
    && short < c.CODEX_S_BOOST_EXIT && pace < c.CODEX_W_EX_EXIT;

  let next = 'BASELINE';
  let scenario = 9;
  let reason = '当前配额处于正常区间，维持日常基准。';

  if (shortActionable || short === 100) {
    next = 'ALL_GEMINI';
    scenario = 3;
    reason = 'Codex 5 小时配额耗尽或达到临界，整表彻底撤出 Codex。';
  } else if (weeklyCrit || weekly.used === 100) {
    next = 'ALL_GEMINI';
    scenario = 4;
    reason = 'Codex 周配额严重超前或见底，整表彻底撤出 Codex。';
  } else if (boostEnter || boostHold) {
    next = 'BOOST';
    scenario = boostEnter ? 5 : 9;
    reason = boostEnter ? 'Codex 额度明显富余，顺风拉高思考档位。' : 'Codex 顺风拉高处于回差区间，维持当前档位。';
  } else if (!codexExit && current.mode === 'ALL_GEMINI') {
    next = 'ALL_GEMINI';
    reason = 'Codex 配额处于回差区间，继续保持纯 Gemini 模式。';
  } else if (!codexExit && current.mode === 'CUSTOM') {
    return result(9, 'Codex 配额处于回差区间，保留自定义模型表。');
  }

  const deepBoost = next === 'BOOST' && pace <= c.CODEX_W_EX_DEEP_BOOST;
  if (switchTo) {
    scenario = 7;
    reason = '活动 Antigravity 周配额达到人工切号条件。';
  }
  if (next === 'ALL_GEMINI') reminders.push(NEON_REMINDER, ALL_GEMINI_REMINDER);

  const target = { agy: current.agy, mode: next, deepBoost };
  const change = Object.keys(target).some((key) => target[key] !== current[key]);
  if (scenario === 9 && change && next === 'BASELINE') reason = 'Codex 配额已恢复或重置，切回日常基准。';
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

function rowChanges(beforeText, afterText) {
  const before = parseSheet(beforeText);
  const after = parseSheet(afterText);
  const list = [];
  for (const [role, nextValue] of after) {
    const prevValue = before.get(role) ?? null;
    if (prevValue !== nextValue) list.push({ role, before: prevValue, after: nextValue });
  }
  return list;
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

function checkUpstreamValidation(checked, mode) {
  if (!checked.error && checked.status === 0) return;
  const stderr = (checked.stderr ?? '').trim();
  const lines = (checked.stdout ?? '').trim().split(/\r?\n/).filter(Boolean);
  if (mode === 'ALL_GEMINI' && !checked.error && checked.status === 1 && !stderr && lines.length > 0
    && lines.every((line) => PANEL_FAMILY_WARNING.test(line))) {
    return;
  }
  throw new Error(`官方校验失败：${checked.error?.message ?? `${checked.stdout ?? ''}${checked.stderr ?? ''}`.trim()}`);
}

function applyCandidate({ path, realPath, original, candidate, mode, t3Home, cachesDir, catalog }) {
  assertInvariants(candidate, mode);
  const validator = validatorPath(t3Home);
  const scratch = fs.mkdtempSync(join(dirname(realPath), '.pstack-tune-'));
  const temporary = join(scratch, `${randomUUID()}.md`);
  try {
    if (!catalog) {
      catalog = join(scratch, 'catalog.json');
      fs.writeFileSync(catalog, JSON.stringify(cacheCatalog(cachesDir)), { flag: 'wx' });
    }
    const modeBits = fs.statSync(realPath).mode & 0o777;
    fs.writeFileSync(temporary, candidate, { flag: 'wx', mode: modeBits, flush: true });
    if (process.platform !== 'win32') fs.chmodSync(temporary, modeBits);
    const checked = spawnSync(process.execPath, [validator, temporary, catalog], { encoding: 'utf8', timeout: 15_000 });
    checkUpstreamValidation(checked, mode);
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
  const stateText = (state) => state ? [
    state.mode, state.agy, state.deepBoost && '面板 Sol xhigh',
  ].filter(Boolean).join(' + ') : '未知';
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
  if (report.applied) lines.push(`已通过校验并原子更新 ${report.applied}`);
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
    alerts: [], reminders: [], changes: [], diff: '', applied: null,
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
      assertInvariants(candidate, decision.target.mode);
      report.changes = rowChanges(original, candidate);
      report.diff = candidateDiff(original, candidate);
      if (values.apply && report.diff) {
        report.applied = applyCandidate({
          path, realPath, original, candidate, mode: decision.target.mode, t3Home, cachesDir, catalog: values.catalog,
        });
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
