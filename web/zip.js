// A minimal zip file: PNGs are already compressed, so they are stored as they are.
const table = Uint32Array.from({ length: 256 }, (_, n) => {
  for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
  return n;
});
export function crc32(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) crc = table[(crc ^ byte) & 255] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

// files: [{ name, bytes }], with plain ASCII names.
export function zip(files, when = new Date()) {
  const time = (when.getHours() << 11) | (when.getMinutes() << 5) | (when.getSeconds() >> 1);
  const date = ((when.getFullYear() - 1980) << 9) | ((when.getMonth() + 1) << 5) | when.getDate();
  const parts = [], index = [];
  let at = 0;
  const record = (size, fields) => {
    const view = new DataView(new ArrayBuffer(size));
    for (const [offset, width, value] of fields) view[width === 2 ? "setUint16" : "setUint32"](offset, value, true);
    return new Uint8Array(view.buffer);
  };
  for (const { name, bytes } of files) {
    const label = new TextEncoder().encode(name), crc = crc32(bytes), size = bytes.length;
    const shared = (o) => [[o, 2, 20], [o + 6, 2, time], [o + 8, 2, date], [o + 10, 4, crc],
      [o + 14, 4, size], [o + 18, 4, size], [o + 22, 2, label.length]];
    parts.push(record(30, [[0, 4, 0x04034b50], ...shared(4)]), label, bytes);
    index.push(record(46, [[0, 4, 0x02014b50], [4, 2, 20], ...shared(6), [42, 4, at]]), label);
    at += 30 + label.length + size;
  }
  const length = index.reduce((n, p) => n + p.length, 0);
  const end = record(22, [[0, 4, 0x06054b50], [8, 2, files.length], [10, 2, files.length],
    [12, 4, length], [16, 4, at]]);
  return new Blob([...parts, ...index, end], { type: "application/zip" });
}
