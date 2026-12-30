import { identity, mul, trs, transform, normalTransform } from './math.js';
export function parseGLB(buffer) {
    const v = new DataView(buffer);
    if (buffer.byteLength < 28 || buffer.byteLength > 64000000 || v.getUint32(0, true) !== 0x46546c67 || v.getUint32(4, true) !== 2 || v.getUint32(8, true) !== buffer.byteLength)
        throw new Error('Invalid GLB');
    const n = v.getUint32(12, true);
    if (n + 28 > buffer.byteLength || v.getUint32(16, true) !== 0x4e4f534a)
        throw new Error('Invalid GLB JSON chunk');
    const doc = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 20, n)));
    const bin = 20 + n + 8;
    if (v.getUint32(24 + n, true) !== 0x004e4942)
        throw new Error('Missing GLB binary');
    function acc(index) { const a = doc.accessors[index], bv = doc.bufferViews[a.bufferView]; const width = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 }[a.type]; const size = { 5121: 1, 5123: 2, 5125: 4, 5126: 4 }[a.componentType]; if (!width || !size || a.count > 1000000 || a.count < 1)
        throw new Error('Unsupported accessor'); const start = bin + (bv.byteOffset || 0) + (a.byteOffset || 0), stride = bv.byteStride || width * size; if (start + (a.count - 1) * stride + width * size > buffer.byteLength)
        throw new Error('Accessor bounds'); return Array.from({ length: a.count }, (_, j) => Array.from({ length: width }, (_, k) => { const p = start + j * stride + k * size; return a.componentType === 5126 ? v.getFloat32(p, true) : a.componentType === 5125 ? v.getUint32(p, true) : a.componentType === 5123 ? v.getUint16(p, true) : v.getUint8(p); })); }
    const result = [];
    const visited = new Set();
    function visit(index, parent) { if (visited.has(index) || visited.size > 512)
        throw new Error('Invalid scene graph'); visited.add(index); const node = doc.nodes[index], world = mul(parent, trs(node)); if (node.mesh !== undefined) {
        const id = node.extras?.bible3d_part_id;
        if (!id)
            throw new Error('Missing semantic part ID');
        for (const prim of doc.meshes[node.mesh].primitives) {
            if (prim.mode !== undefined && prim.mode !== 4)
                throw new Error('Only triangles supported');
            const positions = acc(prim.attributes.POSITION).map(p => transform(world, p)), normals = acc(prim.attributes.NORMAL).map(p => normalTransform(world, p));
            const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
            for (const p of positions)
                for (let i = 0; i < 3; i++) {
                    lo[i] = Math.min(lo[i], p[i]);
                    hi[i] = Math.max(hi[i], p[i]);
                }
            const center = lo.map((v, i) => (v + hi[i]) / 2);
            const color = (doc.materials[prim.material]?.pbrMetallicRoughness?.baseColorFactor || [.5, .5, .5, 1]).slice(0, 3);
            result.push({ id, label: node.extras?.bible3d_label || id, positions: new Float32Array(positions.flat()), normals: new Float32Array(normals.flat()), indices: new Uint32Array(acc(prim.indices).flat()), color, center });
        }
    } for (const child of node.children || [])
        visit(child, world); }
    for (const node of doc.scenes[doc.scene || 0].nodes)
        visit(node, identity());
    if (!result.length)
        throw new Error('No model components');
    return result;
}
