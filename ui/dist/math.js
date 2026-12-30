export const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
export const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const scale = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
export const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
export const norm = (v) => scale(v, 1 / (Math.hypot(...v) || 1));
export const identity = () => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
export function mul(a, b) { return Array.from({ length: 16 }, (_, i) => { let n = 0; const r = i % 4, c = Math.floor(i / 4); for (let k = 0; k < 4; k++)
    n += a[k * 4 + r] * b[c * 4 + k]; return n; }); }
export function transform(m, p, w = 1) { const d = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15] * w; return [0, 1, 2].map(r => (m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r] * w) / (w && d ? d : 1)); }
export function lookAt(eye, target) { const z = norm(sub(eye, target)), x = norm(cross([0, 1, 0], z)), y = cross(z, x); return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1]; }
export function perspective(aspect, near, far) { const f = 1 / Math.tan(Math.PI / 8); return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, 2 * far * near / (near - far), 0]; }
export function inverse(m) { const rows = Array.from({ length: 4 }, (_, r) => [...Array.from({ length: 4 }, (_, c) => m[c * 4 + r]), ...Array.from({ length: 4 }, (_, c) => r === c ? 1 : 0)]); for (let c = 0; c < 4; c++) {
    let pivot = c;
    for (let r = c + 1; r < 4; r++)
        if (Math.abs(rows[r][c]) > Math.abs(rows[pivot][c]))
            pivot = r;
    [rows[c], rows[pivot]] = [rows[pivot], rows[c]];
    const n = rows[c][c];
    if (Math.abs(n) < 1e-14)
        throw new Error('Singular transform');
    rows[c] = rows[c].map(v => v / n);
    for (let r = 0; r < 4; r++)
        if (r !== c) {
            const factor = rows[r][c];
            rows[r] = rows[r].map((v, k) => v - factor * rows[c][k]);
        }
} return Array.from({ length: 16 }, (_, i) => rows[i % 4][4 + Math.floor(i / 4)]); }
export function normalTransform(m, n) { const inv = inverse(m); return norm([dot([inv[0], inv[1], inv[2]], n), dot([inv[4], inv[5], inv[6]], n), dot([inv[8], inv[9], inv[10]], n)]); }
export function trs(node) { if (node.matrix)
    return node.matrix; const [x, y, z, w] = node.rotation || [0, 0, 0, 1], s = node.scale || [1, 1, 1], t = node.translation || [0, 0, 0]; return [(1 - 2 * y * y - 2 * z * z) * s[0], (2 * x * y + 2 * z * w) * s[0], (2 * x * z - 2 * y * w) * s[0], 0, (2 * x * y - 2 * z * w) * s[1], (1 - 2 * x * x - 2 * z * z) * s[1], (2 * y * z + 2 * x * w) * s[1], 0, (2 * x * z + 2 * y * w) * s[2], (2 * y * z - 2 * x * w) * s[2], (1 - 2 * x * x - 2 * y * y) * s[2], 0, ...t, 1]; }
export function intersect(origin, dir, a, b, c) { const e1 = sub(b, a), e2 = sub(c, a), h = cross(dir, e2), det = dot(e1, h); if (Math.abs(det) < 1e-10)
    return null; const inv = 1 / det, s = sub(origin, a), u = inv * dot(s, h); if (u < 0 || u > 1)
    return null; const q = cross(s, e1), v = inv * dot(dir, q); if (v < 0 || u + v > 1)
    return null; const t = inv * dot(e2, q); return t > 1e-7 ? t : null; }
