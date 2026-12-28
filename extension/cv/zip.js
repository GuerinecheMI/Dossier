/* Unpacking: compressed parts of a PDF, and the files inside a zip (Word files and LinkedIn's data export are zips). */
const MOST = 40_000_000; // bytes, so a small file can't unpack into gigabytes

/* What can be unpacked, even when the end is damaged. kind is "deflate" (PDF) or "deflate-raw" (zip). */
export async function inflate(bytes, kind) {
  const stream = new DecompressionStream(kind), writer = stream.writable.getWriter(), reader = stream.readable.getReader(), parts = [];
  writer.write(bytes).catch(() => {});
  writer.close().catch(() => {});
  let size = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > MOST) { reader.cancel().catch(() => {}); throw new Error("That file is too big"); }
      parts.push(value);
    }
  } catch (e) { if (size > MOST) throw e; }
  const out = new Uint8Array(size);
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

/* [{name, read()}] for the files in a zip, from the list at its end. */
export function unzip(bytes) {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), out = [];
  let end = bytes.length - 22;
  while (end >= 0 && v.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new Error("That zip file is damaged");
  let at = v.getUint32(end + 16, true);
  for (let n = v.getUint16(end + 10, true); n > 0 && at + 46 <= bytes.length && v.getUint32(at, true) === 0x02014b50; n--) {
    const how = v.getUint16(at + 10, true), size = v.getUint32(at + 20, true), long = v.getUint16(at + 28, true), start = v.getUint32(at + 42, true);
    const name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + long));
    out.push({ name, async read() {
      const from = start + 30 + v.getUint16(start + 26, true) + v.getUint16(start + 28, true), data = bytes.subarray(from, from + size);
      return new TextDecoder().decode(how === 0 ? data : await inflate(data, "deflate-raw"));
    } });
    at += 46 + long + v.getUint16(at + 30, true) + v.getUint16(at + 32, true);
  }
  return out;
}
