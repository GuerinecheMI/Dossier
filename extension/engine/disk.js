/* Files that stay: a small folder for Python whose files live in the extension's private storage (OPFS). SQLite reads and writes
   parts of its file, so a database of any size never has to be copied as a whole. Only works in a worker. */
const ENOENT = 44, EPERM = 63, EINVAL = 28;

async function handle(folder, name) {
  const file = await folder.getFileHandle(name, { create: true });
  for (let tries = 0; ; tries++) { // for a moment after an update the old copy may still hold it
    try { return await file.createSyncAccessHandle(); } catch (e) { if (tries >= 40) throw e; await new Promise((r) => setTimeout(r, 250)); }
  }
}

export async function mount(FS, at, names) {
  const folder = await (await navigator.storage.getDirectory()).getDirectoryHandle("data", { create: true });
  const handles = Object.fromEntries(await Promise.all(names.map(async (n) => [n, await handle(folder, n)])));
  const nope = (code) => { throw new FS.ErrnoError(code); };
  const attr = (node, size) => ({ dev: 1, ino: node.id, mode: node.mode, nlink: 1, uid: 0, gid: 0, rdev: 0, size, atime: new Date(node.at), mtime: new Date(node.at), ctime: new Date(node.at), blksize: 4096, blocks: Math.ceil(size / 4096) });
  const file = {
    node: { getattr: (node) => attr(node, node.handle.getSize()), setattr(node, a) { if (a.size !== undefined) { node.handle.truncate(a.size); node.at = Date.now(); } } },
    stream: {
      read: (s, buffer, offset, length, position) => s.node.handle.read(buffer.subarray(offset, offset + length), { at: position }),
      write(s, buffer, offset, length, position) {
        s.node.at = Date.now();
        const done = s.node.handle.write(buffer.subarray(offset, offset + length), { at: position });
        if (done !== length) nope(51); // no space left
        return done;
      },
      fsync(s) { s.node.handle.flush(); return 0; },
      llseek(s, offset, whence) { const to = whence === 1 ? s.position + offset : whence === 2 ? s.node.handle.getSize() + offset : offset; return to < 0 ? nope(EINVAL) : to; },
    },
  };
  const dir = { getattr: (node) => attr(node, 4096), setattr() {}, lookup: () => nope(ENOENT), mknod: () => nope(EPERM), rename: () => nope(EPERM), rmdir: () => nope(EPERM), symlink: () => nope(EPERM),
    unlink: () => nope(EPERM), readdir: () => [".", "..", ...names] };
  FS.mkdirTree(at);
  FS.mount({ mount() {
    const root = FS.createNode(null, "/", 0o40777, 0);
    Object.assign(root, { node_ops: dir, stream_ops: { llseek: file.stream.llseek }, at: Date.now() });
    for (const name of names) Object.assign(FS.createNode(root, name, 0o100666, 0), { node_ops: file.node, stream_ops: file.stream, handle: handles[name], at: Date.now() });
    return root;
  } }, {}, at);
}
