import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';

const within = (root, file) => {
  const relative = path.relative(root, file);
  return !path.isAbsolute(relative) && !relative.split(path.sep).includes('..');
};
const missing = () => Object.assign(new Error('synthetic missing path'), { code: 'ENOENT' });

// Unscripted paths outside scratchRoots are synthetic directories or ENOENT, never host I/O.
export function createSourceAncestryIO({ scratchRoots, io = fs, entries = new Map() }) {
  if (!scratchRoots?.length || scratchRoots.some(root => !path.isAbsolute(root))) throw new Error('scratch roots required');
  const roots = scratchRoots.map(root => path.resolve(root)), trace = [];
  const parents = new Set();
  for (const root of roots) {
    let current = path.dirname(root);
    while (true) {
      parents.add(current);
      if (path.dirname(current) === current) break;
      current = path.dirname(current);
    }
  }
  const scripted = (file, operation) => {
    let node = entries.get(file);
    if (typeof node === 'function') node = node({ operation, path: file, trace });
    if (node instanceof Error) throw node;
    if (node === undefined && parents.has(file)) node = { type: 'directory' };
    if (!node) throw missing();
    if (typeof node === 'string' || Buffer.isBuffer(node)) node = { type: 'file', bytes: node };
    return node;
  };
  const bytes = node => Buffer.from(node.bytes ?? '');
  const stat = (file, node) => ({
    dev: 1, ino: parseInt(createHash('sha256').update(file).digest('hex').slice(0, 10), 16),
    size: node.size ?? (node.type === 'file' ? bytes(node).length : 0),
    mtimeMs: node.mtimeMs ?? 1, ctimeMs: node.ctimeMs ?? 1,
    isFile: () => node.type === 'file', isDirectory: () => node.type === 'directory',
    isSymbolicLink: () => node.type === 'symlink',
  });
  const wrapped = {};
  const perform = async (operation, input, args, hops = 0) => {
      const file = path.resolve(input), external = !roots.some(root => within(root, file));
      trace.push({ operation, path: file, external });
      if (hops > 40) throw Object.assign(new Error('synthetic symlink limit'), { code: 'ELOOP' });
      const prefixes = [];
      let prefix = path.dirname(file);
      while (path.dirname(prefix) !== prefix) { prefixes.unshift(prefix); prefix = path.dirname(prefix); }
      for (const parent of prefixes) {
        if (!entries.has(parent)) continue;
        const node = scripted(parent, 'lookup');
        if (node.type === 'symlink') {
          const target = path.resolve(path.dirname(parent), node.target);
          return perform(operation, path.join(target, path.relative(parent, file)), args, hops + 1);
        }
      }
      if (!external && !entries.has(file)) return io[operation](input, ...args);
      const node = scripted(file, operation);
      if (node.type === 'symlink' && !['lstat', 'readlink'].includes(operation)) {
        if (operation === 'open' && typeof args[0] === 'number' && (args[0] & (constants.O_NOFOLLOW ?? 0))) {
          throw Object.assign(new Error('synthetic final symlink'), { code: 'ELOOP' });
        }
        return perform(operation, path.resolve(path.dirname(file), node.target), args, hops + 1);
      }
      if (operation === 'realpath') return file;
      if (operation === 'stat' || operation === 'lstat') return stat(file, node);
      if (operation === 'readlink') {
        if (node.type !== 'symlink') throw new Error('synthetic non-symlink');
        return node.target;
      }
      if (operation === 'open') {
        if (node.type !== 'file') throw new Error('synthetic non-file open');
        return {
          async stat() { trace.push({ operation: 'fstat', path: file, external }); return stat(file, scripted(file, 'fstat')); },
          async read(buffer, offset, length, position) {
            trace.push({ operation: 'read', path: file, external });
            const content = bytes(scripted(file, 'read'));
            const size = Math.max(0, Math.min(length, content.length - position));
            content.copy(buffer, offset, position, position + size);
            return { bytesRead: size, buffer };
          },
          async close() { trace.push({ operation: 'close', path: file, external }); scripted(file, 'close'); },
        };
      }
      if (node.type !== 'directory') throw new Error('synthetic non-directory');
      const children = node.entries ?? [...entries.keys()]
        .filter(child => path.dirname(child) === file)
        .map(child => ({ name: path.basename(child), type: scripted(child, 'dirent').type }));
      const dirent = entry => ({ name: entry.name,
        isFile: () => entry.type === 'file', isDirectory: () => entry.type === 'directory',
        isSymbolicLink: () => entry.type === 'symlink',
      });
      if (operation === 'readdir') return args[0]?.withFileTypes ? children.map(dirent) : children.map(entry => entry.name);
      let index = 0;
      return {
        async read() { trace.push({ operation: 'dir-read', path: file, external }); return index < children.length ? dirent(children[index++]) : null; },
        async close() { trace.push({ operation: 'dir-close', path: file, external }); scripted(file, 'dir-close'); },
      };
  };
  for (const operation of ['realpath', 'stat', 'lstat', 'readlink', 'open', 'opendir', 'readdir']) {
    wrapped[operation] = (input, ...args) => perform(operation, input, args);
  }
  return { io: wrapped, trace };
}
