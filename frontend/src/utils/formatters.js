const fmtSizeCache = new Map();

export function fmtSize(bytes) {
  if (bytes == null || Number.isNaN(Number(bytes))) return "—";
  const cached = fmtSizeCache.get(bytes);
  if (cached) return cached;
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = Number(bytes);
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  const result = `${value.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
  if (fmtSizeCache.size > 5000) fmtSizeCache.clear();
  fmtSizeCache.set(bytes, result);
  return result;
}

export function fmtNum(value) {
  return value == null ? "—" : Number(value).toLocaleString("es-ES");
}

