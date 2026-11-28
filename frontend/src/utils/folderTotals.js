// Utilidades puras para mantener coherentes los totales locales (carpetas, resumen)
// tras eliminar un archivo o carpeta, sin necesidad de volver a escanear.

// Normaliza una ruta para compararla: separador "/", sin "/" final y en minúsculas
// (las rutas de Windows no distinguen mayúsculas de minúsculas).
export const normalizePathKey = (p) =>
  String(p || "").replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();

// true si `path` es `base` o está dentro de `base` (admite "\" y "/").
export function isPathWithin(path, base) {
  const n = normalizePathKey(path);
  const b = normalizePathKey(base);
  return n === b || n.startsWith(b + "/");
}

const isSep = (code) => code === 47 || code === 92; // "/" o "\"
const hasOwn = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);

// Quita los separadores finales de la ruta original (conserva mayúsculas y separadores).
function trimTrailingSeps(p) {
  let end = p.length;
  while (end > 0 && isSep(p.charCodeAt(end - 1))) end--;
  return end === p.length ? p : p.slice(0, end);
}

// Índice perezoso "ruta normalizada -> clave de `folders`" para localizar carpetas sin distinguir
// mayúsculas ni separadores. Se construye (O(n), una sola vez) la primera vez que una búsqueda
// por clave exacta no basta, y después se reutiliza mientras `folders` sea el MISMO objeto.
// Quien añada claves a `folders` por su cuenta (p. ej. el escaneo) debe llamar a `invalidate()`;
// las eliminaciones hechas por `applyDeleteToFoldersInPlace` mantienen el índice al día.
// Supone una clave por ruta normalizada (el escáner emite cada carpeta una sola vez).
export function createFolderIndex() {
  let source = null;
  let map = null;
  return {
    keyFor(folders, norm) {
      if (map === null || source !== folders) {
        map = new Map();
        source = folders;
        for (const key of Object.keys(folders)) {
          const n = normalizePathKey(folders[key]?.path ?? key);
          if (!map.has(n)) map.set(n, key);
        }
      }
      return map.get(norm);
    },
    forget(norm) { if (map !== null) map.delete(norm); },
    invalidate() { map = null; source = null; },
  };
}

// Primera de `candidates` que es clave de `folders` y cuya ruta normaliza a `norm`, o undefined.
function exactKey(folders, candidates, norm) {
  for (const cand of candidates) {
    if (cand && hasOwn(folders, cand) && normalizePathKey(folders[cand]?.path ?? cand) === norm) {
      return cand;
    }
  }
  return undefined;
}

// Busca primero la clave exacta (O(1): el escáner y el índice emiten las rutas con la misma
// forma) y solo si falla recurre al índice normalizado.
const lookupKey = (folders, candidates, norm, index) =>
  exactKey(folders, candidates, norm) ?? index.keyFor(folders, norm);

// Clave de `folders` cuya ruta coincide exactamente con `path` (misma ruta o solo difiere en el
// separador final), SIN recurrir al índice normalizado: O(1). undefined si no hay.
export function findFolderKeyExact(folders, path) {
  if (!folders) return undefined;
  const raw = String(path || "");
  return exactKey(folders, [raw, trimTrailingSeps(raw)], normalizePathKey(raw));
}

// Clave de la entrada de `folders` cuya ruta coincide con `path` sin distinguir mayúsculas ni
// separadores, o undefined. Con un `index` persistente solo la primera búsqueda fallida es O(n).
export function findFolderKey(folders, path, index = createFolderIndex()) {
  if (!folders) return undefined;
  const raw = String(path || "");
  return lookupKey(folders, [raw, trimTrailingSeps(raw)], normalizePathKey(raw), index);
}

// Entrada de `folders` cuya ruta coincide exactamente con `path`, o null.
export function findFolderEntry(folders, path, index) {
  const key = findFolderKey(folders, path, index);
  return key === undefined ? null : folders[key];
}

// Calcula qué claves cambian al eliminar `deletedPath`:
//  - ancestors: claves de las carpetas ancestras, recorriendo la cadena de padres de la ruta
//    (O(profundidad), sin recorrer todo `folders`);
//  - removed: [clave, ruta normalizada] de la carpeta eliminada y de sus descendientes.
// `isFile`: true = es un archivo (solo se actualizan ancestros: no hay nada que buscar abajo);
// false = es una carpeta (se recorren siempre los descendientes); undefined = se deduce de si la
// ruta es una carpeta conocida. El recorrido de descendientes es O(n) y solo ocurre para carpetas.
function planDelete(folders, deletedPath, index, { isFile, scanRoot }) {
  const raw = String(deletedPath || "");
  const base = normalizePathKey(raw);
  const trimmed = trimTrailingSeps(raw);
  const scanPrefix = scanRoot == null ? null : normalizePathKey(scanRoot) + "/";

  const ancestors = [];
  for (let i = trimmed.length - 1; i >= 0; i--) {
    if (!isSep(trimmed.charCodeAt(i))) continue;
    // En una serie de separadores seguidos solo cuenta el primero (el resto normaliza igual).
    if (i > 0 && isSep(trimmed.charCodeAt(i - 1))) continue;
    const prefix = trimmed.slice(0, i);
    const norm = normalizePathKey(prefix);
    // El escáner solo emite nodos por debajo de la raíz escaneada.
    if (scanPrefix !== null && !norm.startsWith(scanPrefix)) break;
    const key = lookupKey(folders, [prefix, trimmed.slice(0, i + 1)], norm, index);
    if (key !== undefined) ancestors.push(key);
  }

  const removed = [];
  if (isFile === false || (isFile !== true && lookupKey(folders, [raw, trimmed], base, index) !== undefined)) {
    const below = base + "/";
    for (const key of Object.keys(folders)) {
      const n = normalizePathKey(folders[key]?.path ?? key);
      if (n === base || n.startsWith(below)) removed.push([key, n]);
    }
  }
  return { ancestors, removed };
}

const sanitize = (n) => (Number.isFinite(n) ? Math.max(0, n) : 0);

// Aplica el plan sobre `target` (que se muta): las ancestras se sustituyen por una entrada nueva
// (nunca se muta la entrada: pueden compartirla instantáneas de estado) y las eliminadas se borran.
function applyPlan(target, plan, subBytes, subFiles, index) {
  for (const key of plan.ancestors) {
    const f = target[key];
    target[key] = {
      ...f,
      size: Math.max(0, (f?.size || 0) - subBytes),
      file_count: Math.max(0, (f?.file_count || 0) - subFiles),
    };
  }
  for (const [key, norm] of plan.removed) {
    delete target[key];
    index?.forget(norm);
  }
}

// Aplica la eliminación de `deletedPath` a un mapa de carpetas { ruta: {size, file_count, ...} }:
//  - elimina la carpeta eliminada y todas sus descendientes;
//  - resta `bytes` y `files` a cada carpeta ancestra presente (los tamaños son recursivos).
// No muta el mapa original: si algo cambia devuelve una copia (una sola) y, si no, el mismo objeto.
// Devuelve { folders, removedFolders, updatedFolders }.
// opts: { index, isFile, scanRoot } (ver `createFolderIndex` y `planDelete`).
export function applyDeleteToFolders(folders, deletedPath, bytes = 0, files = 0, opts = {}) {
  const src = folders || {};
  const plan = planDelete(src, deletedPath, opts.index ?? createFolderIndex(), opts);
  if (plan.ancestors.length === 0 && plan.removed.length === 0) {
    return { folders: src, removedFolders: 0, updatedFolders: 0 };
  }
  const next = { ...src };
  applyPlan(next, plan, sanitize(bytes), sanitize(files));
  return { folders: next, removedFolders: plan.removed.length, updatedFolders: plan.ancestors.length };
}

// Igual que `applyDeleteToFolders` pero MUTA `folders` (el contenedor, no las entradas): coste
// O(profundidad) para un archivo, sin copiar el mapa. Pensada para el acumulador privado
// (`foldersRef`); mantiene al día `opts.index`. Devuelve { folders, removedFolders, updatedFolders }.
export function applyDeleteToFoldersInPlace(folders, deletedPath, bytes = 0, files = 0, opts = {}) {
  const index = opts.index ?? createFolderIndex();
  const plan = planDelete(folders, deletedPath, index, opts);
  applyPlan(folders, plan, sanitize(bytes), sanitize(files), index);
  return { folders, removedFolders: plan.removed.length, updatedFolders: plan.ancestors.length };
}

// Las `n` entradas de mayor tamaño, de mayor a menor (equivale a `sort` + `slice(0, n)`, también
// en empates, pero en O(N) en lugar de O(N log N): importante con cientos de miles de carpetas).
export function topFoldersBySize(folders, n) {
  const list = [];
  if (!(n > 0)) return list;
  for (const key of Object.keys(folders || {})) {
    const f = folders[key];
    if (!f) continue;
    const size = f.size || 0;
    if (list.length === n && size <= (list[n - 1].size || 0)) continue;
    // Inserción ordenada (tras los de igual tamaño, para ser estable) en una lista de ≤ n elementos
    let lo = 0, hi = list.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if ((list[mid].size || 0) >= size) lo = mid + 1; else hi = mid;
    }
    list.splice(lo, 0, f);
    if (list.length > n) list.pop();
  }
  return list;
}
