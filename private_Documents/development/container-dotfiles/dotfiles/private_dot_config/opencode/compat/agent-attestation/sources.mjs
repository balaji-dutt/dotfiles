import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { run } from '../../attestation/shared/process.mjs';
import { digest, portable } from '../../attestation/shared/records.mjs';

const MIB = 1024 * 1024;
const INTAKE = 'configs/opencode-v2/macos-2.4.5/specialist-intake/';
const DEPLOYMENT = 'configs/opencode-v2/macos-deployment/';
const OWNER_MANIFEST = 'acadacb02b5cc7f4a9339139ecc22fdfd2e8a614dce144b5c068d0ea3e515872';
const DELIVERY = '2b25ddf1fab5d056a6819af59d8ec5176b9cc90a';
const GENERATOR = 'e5c3140552da31b99e553acb0a49899a66c55d57';
const REFERENCE = '891bb1ba27226896e237752663fa4d9e5067ed1d';
const nativeGenerated = text => /# generated-by: agentic-tooling opencode-v2/.test(text);
const absent = error => error?.code === 'ENOENT';
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const fail = () => { throw new Error('source-unavailable'); };
const relative = (root, file) => {
  const value = path.relative(root, file).split(path.sep).join('/');
  return portable(value) && !value.split('/').includes('..') ? value : undefined;
};
const inside = (root, file) => root === file || Boolean(relative(root, file));
const safe = file => !file.split(/[\\/]/).some(part =>
  /^(?:\.env(?:\..*)?|(?:credentials?|secrets?)(?:\..*)?|auth\.json|\.ssh|\.aws|\.gnupg)$/i.test(part)) && !/[\x00-\x1f]/.test(file);

export function parseJsonc(text) {
  let index = 0;
  const skip = () => {
    while (index < text.length) {
      if (/\s/.test(text[index])) { index++; continue; }
      if (text.slice(index, index + 2) === '//') {
        index += 2;
        while (index < text.length && text[index] !== '\n') index++;
        continue;
      }
      if (text.slice(index, index + 2) === '/*') {
        const end = text.indexOf('*/', index + 2);
        if (end < 0) fail();
        index = end + 2; continue;
      }
      break;
    }
  };
  const string = () => {
    const start = index++;
    while (index < text.length) {
      const char = text[index++];
      if (char === '\\') index++;
      else if (char === '"') return JSON.parse(text.slice(start, index));
    }
    fail();
  };
  const value = depth => {
    if (depth > 64) fail();
    skip();
    if (text[index] === '"') return string();
    if (text[index] === '{' || text[index] === '[') {
      const map = text[index++] === '{', end = map ? '}' : ']';
      const result = map ? Object.create(null) : [];
      skip();
      if (text[index] === end) { index++; return result; }
      while (index < text.length) {
        skip();
        let key;
        if (map) {
          if (text[index] !== '"') fail();
          key = string(); skip();
          if (Object.hasOwn(result, key) || text[index++] !== ':') fail();
        }
        const item = value(depth + 1);
        if (map) result[key] = item;
        else result.push(item);
        skip();
        if (text[index] === end) { index++; return result; }
        if (text[index++] !== ',') fail();
        skip();
        if (text[index] === end) { index++; return result; }
      }
      fail();
    }
    const match = /^(?:true|false|null|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)/.exec(text.slice(index));
    if (!match) fail();
    index += match[0].length;
    return JSON.parse(match[0]);
  };
  const result = value(0);
  skip();
  if (index !== text.length) fail();
  return result;
}

export function markdownBody(text) {
  if (text.startsWith('\uFEFF')) return undefined;
  if (!text.startsWith('---\n') && !text.startsWith('---\r\n')) return text.trim();
  const match = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/.exec(text);
  if (!match) return undefined;
  let lines = match[1].split(/\r?\n/);
  if (nativeGenerated(match[1])) {
    if (lines.some(line => line.trim() && !/^\s*#/.test(line) && !/^ /.test(line) && !/^(?:description|mode|permissions):/.test(line))) return undefined;
    const start = lines.indexOf('permissions:');
    if (start < 0 || lines.filter(line => line === 'permissions:').length !== 1) return undefined;
    let end = start + 1, rows = 0;
    while (end < lines.length && /^ /.test(lines[end])) {
      if (!/^  - action: (?:edit|shell|webfetch|websearch_cited|codesearch|subagent)$/.test(lines[end]) ||
          !/^    resource: (?:"(?:[^"\\]|\\.)*"|[A-Za-z][\w-]*)$/.test(lines[end + 1] ?? '') ||
          !/^    effect: (?:allow|ask|deny)$/.test(lines[end + 2] ?? '')) return undefined;
      if (lines[end + 1].slice(14).startsWith('"')) {
        try { JSON.parse(lines[end + 1].slice(14)); } catch { return undefined; }
      }
      end += 3;
      if (++rows > 64) return undefined;
    }
    if (!rows) return undefined;
    lines = [...lines.slice(0, start), ...lines.slice(end)];
  }
  const levels = [{ indent: 0, keys: new Set() }];
  let previousIndent = 0, previousMap = false;
  for (const line of lines) {
    if (!line.trim() || /^\s*#/.test(line)) continue;
    const field = /^( *)([A-Za-z_][\w-]*|"(?:[^"\\]|\\.)*"|'[^']*'):(?: +(.*))?$/.exec(line);
    if (!field) return undefined;
    const indent = field[1].length, value = field[3] ?? '';
    let key = field[2];
    if (key.startsWith('"')) { try { key = JSON.parse(key); } catch { return undefined; } }
    else if (key.startsWith("'")) key = key.slice(1, -1);
    if (/^(?:name|system|prompt|disabled|disable)$/.test(key)) return undefined;
    if (indent > previousIndent) {
      if (!previousMap || indent !== previousIndent + 2) return undefined;
      levels.push({ indent, keys: new Set() });
    }
    while (levels.at(-1).indent > indent) levels.pop();
    const level = levels.at(-1);
    if (level.indent !== indent || level.keys.has(key)) return undefined;
    if (indent === 0 && !/^(?:description|mode|model|variant|reasoningEffort|hidden|color|steps|options|permission|permissions|temperature|top_p|tools)$/.test(key)) return undefined;
    if (indent === 0 && key === 'reasoningEffort' && !/^(?:low|medium|high|xhigh|"(?:low|medium|high|xhigh)"|'(?:low|medium|high|xhigh)')$/.test(value)) return undefined;
    level.keys.add(key);
    if (value.startsWith('"')) {
      try { if (typeof JSON.parse(value) !== 'string') return undefined; } catch { return undefined; }
    } else if (value.startsWith("'")) {
      if (!/^'(?:[^']|'')*'$/.test(value)) return undefined;
    } else if (/^[\[\]{}&*!|>@`%]|:\s|\s#|[\t\r]/.test(value)) return undefined;
    previousIndent = indent; previousMap = value === '';
  }
  if (previousMap) return undefined;
  return text.slice(match[0].length).trim();
}

export function createSourceResolver(ctx, {
  env = process.env, execute = run, io = fs,
  preparedSources = ctx.options?.preparedSources,
  configDirectory = fileURLToPath(new URL('../../', import.meta.url)), warn = () => {},
} = {}) {
  let disposed = false;
  const pending = new Set();
  const diagnostic = code => { try { warn(code); } catch {} };

  async function lookup(agentID, signal, deadline) {
    const check = () => { if (disposed || signal.aborted || Date.now() >= deadline) fail(); };
    const step = async promise => { const result = await promise; check(); return result; };
    const reads = new Map(), directories = new Map(), negativeMetadata = new Map();
    check();
    let count = 0;
    const spend = () => { check(); if (++count > 512) fail(); };
    const stamp = stat => [stat.dev, stat.ino, stat.size, stat.mtimeMs, stat.ctimeMs].join(':');

    async function read(file, maximum = MIB, optional = false, remember = true, ambiguity = false) {
      check();
      if (!path.isAbsolute(file) || !safe(file)) fail();
      let real, before;
      try {
        real = await step(io.realpath(file));
        if (!safe(real) || (ambiguity && real !== file)) fail();
        before = await step(io.lstat(real));
      } catch (error) {
        if (optional && absent(error)) {
          if (remember) reads.set(file, { missing: true, maximum, ambiguity });
          return undefined;
        }
        throw error;
      }
      if (!before.isFile() || before.size > maximum) fail();
      const handle = await io.open(real, constants.O_RDONLY | constants.O_NONBLOCK | (constants.O_NOFOLLOW ?? 0));
      try {
        check();
        const opened = await step(handle.stat());
        if (!opened.isFile() || stamp(opened) !== stamp(before)) fail();
        const buffer = Buffer.alloc(opened.size + 1);
        let length = 0;
        while (length < buffer.length) {
          const result = await step(handle.read(buffer, length, buffer.length - length, length));
          if (!result.bytesRead) break;
          length += result.bytesRead;
        }
        const after = await step(handle.stat());
        if (length !== opened.size || stamp(after) !== stamp(opened) || await step(io.realpath(file)) !== real) fail();
        const bytes = buffer.subarray(0, length);
        if (remember) reads.set(file, { maximum, hash: digest(bytes), real, stamp: stamp(after), ambiguity });
        return bytes;
      } finally { await handle.close(); }
    }

    const directory = path.resolve(ctx.location.directory);
    const discoveredRoot = await step(execute('git', ['rev-parse', '--show-toplevel'], directory));
    if (typeof discoveredRoot !== 'string' || !path.isAbsolute(discoveredRoot)) fail();
    const worktree = path.resolve(discoveredRoot);
    if (!inside(worktree, directory) || env.OPENCODE_CONFIG_CONTENT) fail();
    const effective = async () => {
      const result = await step(ctx.agent.get({ agentID, location: { directory } }, { signal }));
      if (result?.location?.directory !== directory || !object(result?.data) || result.data.id !== agentID || typeof result.data.system !== 'string' ||
          !result.data.system.trim() || Buffer.byteLength(result.data.system) > MIB) fail();
      return result.data.system;
    };
    const system = await effective();
    const bases = new Set([path.resolve(configDirectory)]), configs = new Map(), ancestors = [];
    if (env.OPENCODE_CONFIG_DIR) {
      if (!path.isAbsolute(env.OPENCODE_CONFIG_DIR)) fail();
      bases.add(path.resolve(env.OPENCODE_CONFIG_DIR));
    }
    for (const base of bases) for (const name of ['opencode.json', 'opencode.jsonc']) configs.set(path.join(base, name), false);
    if (env.OPENCODE_CONFIG) configs.set(path.resolve(directory, env.OPENCODE_CONFIG), false);
    let current = directory;
    for (let level = 0; ; level++) {
      if (level >= 16) fail();
      ancestors.push(current);
      if (inside(worktree, current)) bases.add(path.join(current, '.opencode'));
      for (const name of ['opencode.json', 'opencode.jsonc', '.opencode/opencode.json', '.opencode/opencode.jsonc']) {
        const file = path.join(current, name);
        if (!configs.has(file)) configs.set(file, !inside(worktree, current));
      }
      if (path.dirname(current) === current) break;
      current = path.dirname(current);
    }
    if (!ancestors.includes(worktree)) fail();
    for (const ancestor of ancestors.toReversed()) {
      if (inside(worktree, ancestor)) continue;
      if (!await negativeStat(ancestor, 'directory')) fail();
    }
    const physicalBases = new Map(), scanBases = [];
    for (const base of bases) {
      try {
        const real = await step(io.realpath(base)), stat = await step(io.stat(base));
        if (!stat.isDirectory()) fail();
        directories.set(base, { real, stamp: stamp(stat) });
        if (!physicalBases.has(real)) { physicalBases.set(real, base); scanBases.push(base); }
      } catch (error) {
        if (!absent(error)) throw error;
        directories.set(base, undefined); scanBases.push(base);
      }
    }

    async function negativeStat(file, type) {
      spend();
      if (!safe(file)) fail();
      try {
        const stat = await step(io.lstat(file));
        if (stat.isSymbolicLink() || (type === 'directory' ? !stat.isDirectory() : !stat.isFile())) fail();
        negativeMetadata.set(file, { stamp: stamp(stat), type });
        return stat;
      } catch (error) {
        if (!absent(error)) throw error;
        negativeMetadata.set(file, { type });
        return undefined;
      }
    }
    const ambiguityBases = new Set();
    for (const ancestor of ancestors.toReversed()) {
      if (inside(worktree, ancestor)) continue;
      const base = path.join(ancestor, '.opencode');
      if (bases.has(base)) continue;
      if (physicalBases.has(base)) {
        for (const name of ['opencode.json', 'opencode.jsonc']) configs.delete(path.join(base, name));
        continue;
      }
      let alias = false;
      spend();
      try {
        const stat = await step(io.lstat(base));
        if (stat.isSymbolicLink()) {
          const link = await step(io.readlink(base));
          const target = path.resolve(path.dirname(base), link);
          const physical = physicalBases.has(target) ? target : directories.get(target)?.real;
          if (!physical || !physicalBases.has(physical)) fail();
          negativeMetadata.set(base, { stamp: stamp(stat), link });
          alias = true;
        }
      } catch (error) { if (!absent(error)) throw error; }
      if (alias) {
        for (const name of ['opencode.json', 'opencode.jsonc']) configs.delete(path.join(base, name));
        continue;
      }
      if (await negativeStat(base, 'directory')) ambiguityBases.add(base);
    }
    const candidates = [];
    const seenConfigs = new Set();
    for (const [file, ambiguity] of configs) {
      spend();
      if (ambiguity) {
        if (path.basename(path.dirname(file)) === '.opencode' && !ambiguityBases.has(path.dirname(file))) continue;
        if (!await negativeStat(file, 'file')) continue;
      }
      const bytes = await read(file, MIB, true, true, ambiguity);
      if (!bytes) continue;
      const real = reads.get(file).real;
      if (seenConfigs.has(real)) continue;
      seenConfigs.add(real);
      const raw = parseJsonc(bytes.toString('utf8'));
      if (!object(raw)) fail();
      const checkKeys = value => {
        for (const name of Object.keys(value)) {
          if (/\{(?:file|env):/.test(name)) fail();
        }
      };
      checkKeys(raw);
      for (const [section, field] of [['agents', 'system'], ['agent', 'prompt'], ['mode', 'prompt']]) {
        if (raw[section] === undefined) continue;
        if (!object(raw[section])) fail();
        checkKeys(raw[section]);
        for (const name of Object.keys(raw[section])) spend();
        if (!Object.hasOwn(raw[section], agentID)) continue;
        const declaration = raw[section][agentID];
        if (!object(declaration)) fail();
        checkKeys(declaration);
        if (ambiguity || section === 'mode') fail();
        if (declaration.disabled || declaration.disable) fail();
        if (!Object.hasOwn(declaration, field)) continue;
        spend();
        const match = typeof declaration[field] === 'string' && /^\{file:([^{}]+)\}$/.exec(declaration[field]);
        if (!match || /[$]|^~(?!\/)/.test(match[1])) fail();
        let target = match[1];
        if (target.startsWith('~/')) {
          const home = process.platform === 'win32' ? env.USERPROFILE : env.HOME;
          if (!home || !path.isAbsolute(home)) fail();
          target = path.join(home, target.slice(2));
        }
        target = path.resolve(path.dirname(file), target);
        if (![...bases, worktree].some(base => inside(base, target))) fail();
        candidates.push({ file: target, markdown: false });
      }
    }

    async function scan(folder, depth = 0, prefix = '', scope = path.dirname(folder), ambiguity = false, flat = false) {
      check();
      if (ambiguity && !await negativeStat(folder, 'directory')) return;
      let real, stat;
      try { real = await step(io.realpath(folder)); stat = await step(io.stat(real)); }
      catch (error) {
        if (absent(error)) { directories.set(folder, undefined); return; }
        throw error;
      }
      if (!stat.isDirectory() || (ambiguity && real !== folder)) fail();
      const realScope = await step(io.realpath(scope));
      if (relative(scope, folder) !== relative(realScope, real) || !inside(realScope, real)) fail();
      directories.set(folder, { real, stamp: stamp(stat) });
      const handle = await io.opendir(folder, { bufferSize: 1 });
      try {
        check();
        if (ambiguity && await step(io.realpath(folder)) !== folder) fail();
        while (true) {
          const entry = await step(handle.read());
          if (!entry) break;
          spend();
          const file = path.join(folder, entry.name), name = prefix + entry.name;
          if (entry.isDirectory()) {
            if (flat) continue;
            if (depth >= 4) fail();
            await scan(file, depth + 1, name + '/', scope, ambiguity, flat);
          } else if (entry.isSymbolicLink()) fail();
          else if (name === agentID + '.md') {
            if (!entry.isFile()) fail();
            if (ambiguity || flat) fail();
            candidates.push({ file, markdown: true });
          }
        }
      } finally { await handle.close(); }
    }
    for (const base of scanBases) {
      for (const name of ['agent', 'agents']) await scan(path.join(base, name));
      for (const name of ['mode', 'modes']) await scan(path.join(base, name), 0, '', base, false, true);
    }
    for (const base of ambiguityBases) {
      for (const name of ['agent', 'agents']) await scan(path.join(base, name), 0, '', base, true);
      for (const name of ['mode', 'modes']) await scan(path.join(base, name), 0, '', base, true, true);
    }
    if (candidates.length !== 1) fail();
    const candidate = candidates[0];
    let owner, sourceFile;
    if (inside(worktree, candidate.file)) { owner = worktree; sourceFile = candidate.file; }
    else {
      owner = await step(execute('chezmoi', ['source-path'], directory));
      sourceFile = await step(execute('chezmoi', ['source-path', candidate.file], directory));
      if (typeof owner !== 'string' || typeof sourceFile !== 'string' || !path.isAbsolute(owner) || !path.isAbsolute(sourceFile)) fail();
    }
    const root = await step(io.realpath(owner)), actual = await step(io.realpath(sourceFile));
    const definition = relative(root, actual);
    if (!definition || definition !== relative(owner, sourceFile)) fail();
    const managedWrapper = ['agent-engineer', 'special-builder'].includes(agentID) && definition === `private_dot_config/opencode/agent/${agentID}.md.tmpl`;
    const loaded = await read(candidate.file, MIB, false, true, managedWrapper), source = await read(sourceFile, MIB, false, true, managedWrapper);
    const text = loaded.toString('utf8');
    const deployed = managedWrapper && preparedSources?.path === DEPLOYMENT + 'source-map.json';
    if (managedWrapper && !deployed) fail();
    const includePath = INTAKE + `config-root/agents/${agentID}.md`;
    const wrapper = Buffer.from(`{{- include "${includePath}" -}}\n`);
    let emittedSource = source;
    if (deployed) {
      if (!candidate.markdown || !nativeGenerated(text) || candidate.file !== path.join(path.resolve(configDirectory), 'agent', `${agentID}.md`) || !source.equals(wrapper)) fail();
      spend();
      emittedSource = await read(path.join(root, includePath), MIB, false, true, true);
    }
    if (!loaded.equals(emittedSource)) fail();
    const body = candidate.markdown ? markdownBody(text) : text.trim();
    if (!body || body !== system || /\{(?:env|file):/.test(body)) fail();
    const manifestFile = path.join(owner, '.agentic-tooling', 'generated-manifest.json');
    const manifestBytes = await read(manifestFile, 4 * MIB, true, true, deployed);
    let pair = { sourceDefinition: definition, sourceDigest: digest(source) };
    const native = nativeGenerated(text);
    let preparedPair;
    if (native) {
      const exactKeys = (value, keys) => object(value) && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
      const hex = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
      const reference = value => exactKeys(value, ['version', 'commit']) && value.version === 'v2.4.5' && value.commit === REFERENCE;
      const manifestRef = value => exactKeys(value, ['path', 'sha256']) && value.path === INTAKE + 'metadata/preparation-manifest.json' && value.sha256 === OWNER_MANIFEST;
      if (!exactKeys(preparedSources, ['path', 'sha256']) || preparedSources.path !== (deployed ? DEPLOYMENT + 'source-map.json' : INTAKE + 'metadata/source-map.json') || !hex(preparedSources.sha256) ||
          !['agent-engineer', 'special-builder'].includes(agentID) || !deployed && definition !== includePath) fail();
      const metadata = async (rel, expected) => {
        spend();
        const bytes = await read(path.join(root, rel), 4 * MIB, false, true, true);
        if (digest(bytes) !== 'sha256:' + expected) fail();
        const raw = bytes.toString('utf8');
        JSON.parse(raw);
        return parseJsonc(raw);
      };
      const map = await metadata(preparedSources.path, preparedSources.sha256);
      if (!exactKeys(map, ['schemaVersion', 'format', 'ownerDeliveryCommit', 'reference', 'ownerManifest', 'intake', 'files']) ||
          map.schemaVersion !== 1 || map.format !== (deployed ? 'dotfiles-native-deployed-source-map' : 'dotfiles-native-source-map') || map.ownerDeliveryCommit !== DELIVERY ||
          !reference(map.reference) || !manifestRef(map.ownerManifest) || !exactKeys(map.intake, ['path', 'sha256']) ||
          map.intake.path !== INTAKE + 'metadata/intake.json' || !hex(map.intake.sha256) || !Array.isArray(map.files) || map.files.length !== 2) fail();
      const ownerManifest = await metadata(map.ownerManifest.path, OWNER_MANIFEST);
      const intake = await metadata(map.intake.path, map.intake.sha256);
      if (!object(ownerManifest) || ownerManifest.schemaVersion !== 1 || ownerManifest.generator !== 'agentic-tooling' ||
          ownerManifest.format !== 'opencode-v2-preparation' || !reference(ownerManifest.reference) ||
          !Array.isArray(ownerManifest.outputs) || ownerManifest.outputs.length !== 55 ||
          !exactKeys(intake, ['schemaVersion', 'format', 'owner', 'payloadRoot', 'files', 'operationalReady', 'registrationAllowed', 'activationAllowed', 'nativeLivePromptfoo']) ||
          intake.schemaVersion !== 1 || intake.format !== 'dotfiles-native-specialist-intake' ||
          !exactKeys(intake.owner, ['deliveryCommit', 'generatorCommit', 'reference', 'manifest']) ||
          intake.owner.deliveryCommit !== DELIVERY || intake.owner.generatorCommit !== GENERATOR || !reference(intake.owner.reference) ||
          !manifestRef(intake.owner.manifest) || intake.payloadRoot !== INTAKE + 'config-root' ||
          intake.operationalReady !== false || intake.registrationAllowed !== false || intake.activationAllowed !== false ||
          intake.nativeLivePromptfoo !== 'unavailable-no-legacy-fallback' || !Array.isArray(intake.files) || intake.files.length !== 22) fail();
      const unique = (rows, key) => {
        const seen = new Set();
        for (const row of rows) {
          spend();
          if (!object(row) || !portable(row[key]) || seen.has(row[key])) fail();
          seen.add(row[key]);
        }
      };
      unique(map.files, 'path'); unique(intake.files, 'path'); unique(ownerManifest.outputs, 'path');
      const skillCounts = new Map([['prompt-engineer', 4], ['prompt-optimizer', 3], ['skill-creator', 3],
        ['skill-reviewer', 2], ['plugin-developer', 3], ['prompt-evaluator', 5]]);
      for (const row of intake.files) {
        const rel = row.path.slice((INTAKE + 'config-root/').length);
        if (row.path !== INTAKE + 'config-root/' + rel || !portable(rel) || rel.split('/').includes('..')) fail();
        const output = ownerManifest.outputs.find(output => output.path === 'reference-v2.4.5/' + rel);
        if (!output || row.ownerOutputPath !== output.path || row.source !== output.source ||
            row.sourceDigest !== 'sha256:' + output.sourceDigest || row.digest !== 'sha256:' + output.digest) fail();
        if (row.kind === 'agent') {
          if (!/^agents\/(?:agent-engineer|special-builder)\.md$/.test(rel)) fail();
        } else {
          const skill = /^skills\/([^/]+)\//.exec(rel)?.[1];
          if (row.kind !== 'skill' || !skillCounts.has(skill)) fail();
          skillCounts.set(skill, skillCounts.get(skill) - 1);
        }
      }
      if ([...skillCounts.values()].some(count => count !== 0)) fail();
      for (const id of ['agent-engineer', 'special-builder']) {
        const destination = INTAKE + `config-root/agents/${id}.md`, output = `reference-v2.4.5/agents/${id}.md`;
        const sourceWrapper = `private_dot_config/opencode/agent/${id}.md.tmpl`;
        const row = map.files.find(row => row.path === (deployed ? sourceWrapper : destination));
        const adopted = intake.files.find(row => row.path === destination);
        const emitted = ownerManifest.outputs.find(row => row.path === output);
        if (!exactKeys(row, ['path', 'outputPath', 'source', 'sourceDigest', 'digest', ...(deployed ? ['includePath', 'wrapperDigest', 'targetPath'] : [])]) || !adopted || !emitted ||
            row.outputPath !== output || row.source !== `agents/${id}.yaml` || emitted.source !== row.source ||
            !hex(emitted.sourceDigest) || !hex(emitted.digest) || row.sourceDigest !== 'sha256:' + emitted.sourceDigest || row.digest !== 'sha256:' + emitted.digest ||
            adopted.kind !== 'agent' || adopted.ownerOutputPath !== output || adopted.source !== row.source ||
            adopted.sourceDigest !== row.sourceDigest || adopted.digest !== row.digest) fail();
        if (deployed && (row.includePath !== destination || row.targetPath !== `agent/${id}.md` ||
            row.wrapperDigest !== digest(Buffer.from(`{{- include "${destination}" -}}\n`)))) fail();
        if (id === agentID) {
          if (digest(emittedSource) !== row.digest || deployed && digest(source) !== row.wrapperDigest) fail();
          preparedPair = { sourceDefinition: row.source, sourceDigest: row.sourceDigest };
        }
      }
      pair = preparedPair;
    }
    if (manifestBytes) {
      if (path.relative(root, await step(io.realpath(manifestFile))).split(path.sep).join('/') !== '.agentic-tooling/generated-manifest.json') fail();
      const manifestText = manifestBytes.toString('utf8');
      JSON.parse(manifestText);
      const manifest = parseJsonc(manifestText);
      if (!object(manifest) || manifest.schemaVersion !== 1 || !Array.isArray(manifest.files)) fail();
      const matches = [];
      for (const entry of manifest.files) {
        spend();
        if (entry?.path === definition || deployed && entry?.path === includePath) matches.push(entry);
      }
      if (matches.length > 1) fail();
      if (matches.length) {
        if (native) fail();
        const entry = matches[0];
        if (entry.kind !== 'agent' || !portable(entry.source) || !/^sha256:[a-f0-9]{64}$/.test(entry.sourceDigest ?? '')) fail();
        pair = { sourceDefinition: entry.source, sourceDigest: entry.sourceDigest };
      } else if (/Generated by agentic-tooling/.test(text)) fail();
    } else if (/Generated by agentic-tooling/.test(text)) fail();
    for (const [file, record] of negativeMetadata) {
      try {
        const stat = await step(io.lstat(file));
        if (!record.stamp || stamp(stat) !== record.stamp) fail();
        if (record.link !== undefined) {
          if (!stat.isSymbolicLink() || await step(io.readlink(file)) !== record.link) fail();
        } else if (stat.isSymbolicLink() || (record.type === 'directory' ? !stat.isDirectory() : !stat.isFile())) fail();
      } catch (error) { if (!record.stamp && absent(error)) continue; throw error; }
    }
    for (const [file, record] of reads) {
      const bytes = await read(file, record.maximum, record.missing, false, record.ambiguity);
      if (record.missing ? bytes !== undefined : !bytes || digest(bytes) !== record.hash) fail();
      if (!record.missing && (await step(io.realpath(file)) !== record.real || stamp(await step(io.stat(file))) !== record.stamp)) fail();
    }
    for (const [folder, record] of directories) {
      try {
        const real = await step(io.realpath(folder)), stat = await step(io.stat(folder));
        if (!record || record.real !== real || record.stamp !== stamp(stat)) fail();
      } catch (error) { if (!record && absent(error)) continue; throw error; }
    }
    if (await effective() !== system) fail();
    check();
    return pair;
  }

  function observe(agentID, { signal, deadline = Date.now() + 2000 } = {}) {
    const noWork = () => ({ result: Promise.resolve({}), settled: Promise.resolve() });
    if (disposed) return noWork();
    if (typeof ctx.agent?.get !== 'function') { diagnostic('source-capability-unavailable'); return noWork(); }
    const until = Math.min(Number.isFinite(deadline) ? deadline : 0, Date.now() + 2000);
    if (pending.size >= 128 || typeof agentID !== 'string' || !portable(agentID) || !path.isAbsolute(ctx.location?.directory ?? '') ||
        signal?.aborted || Date.now() >= until) {
      diagnostic('source-unavailable'); return noWork();
    }
    const controller = new AbortController();
    const abort = () => controller.abort();
    signal?.addEventListener('abort', abort, { once: true });
    pending.add(controller);
    let timer;
    const cancelled = new Promise(resolve => {
      controller.signal.addEventListener('abort', () => resolve({}), { once: true });
      timer = setTimeout(abort, Math.max(0, until - Date.now()));
    });
    const task = lookup(agentID, controller.signal, until).then(
      result => { pending.delete(controller); return result; },
      () => { pending.delete(controller); return {}; },
    );
    const result = (async () => {
      try {
        const result = await Promise.race([task, cancelled]);
        if (controller.signal.aborted || disposed || Date.now() >= until || !result.sourceDefinition) {
          diagnostic('source-unavailable'); return {};
        }
        return result;
      } catch { diagnostic('source-unavailable'); return {}; }
      finally {
        clearTimeout(timer); abort();
        signal?.removeEventListener('abort', abort);
      }
    })();
    return { result, settled: task.then(() => {}) };
  }

  return {
    observe,
    resolve: (agentID, options) => observe(agentID, options).result,
    dispose() { disposed = true; for (const controller of pending) controller.abort(); },
  };
}
