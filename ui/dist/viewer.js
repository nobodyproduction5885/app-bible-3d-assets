import { add, sub, scale, norm, mul, lookAt, perspective, inverse, transform, intersect, dot } from './math.js';
import { parseGLB } from './glb.js';
const vertex = `#version 300 es
precision highp float;
layout(location=0) in vec3 pos;layout(location=1) in vec3 normal;
uniform mat4 mvp;out vec3 n;void main(){n=normal;gl_Position=mvp*vec4(pos,1.0);}`;
const fragment = `#version 300 es
precision highp float;in vec3 n;uniform vec3 base;uniform float selected;uniform float line;out vec4 color;
void main(){vec3 normal=normalize(n);if(!gl_FrontFacing)normal=-normal;float key=max(dot(normal,normalize(vec3(-.6,.9,.8))),0.0);float fill=max(dot(normal,normalize(vec3(.7,.2,-.8))),0.0);vec3 shaded=base*(.25+.67*key+.22*fill);shaded=mix(shaded,shaded*.7+vec3(.34,.18,.035),selected*.65);if(line>.5)shaded=selected>.5?vec3(.70,.41,.10):vec3(.16,.22,.28);color=vec4(pow(max(shaded,vec3(0.0)),vec3(1.0/2.2)),1.0);}`;
export class Viewer {
    canvas;
    gl;
    program = null;
    software = null;
    rendererName = "WebGL2 technical preview";
    meshes = [];
    camera = { yaw: .65, pitch: .34, distance: 2, target: [0, .25, 0] };
    size = 1;
    selected = null;
    wireframe = false;
    isolate = false;
    mvp = [];
    onSelect = () => { };
    onChange = () => { };
    resizeObserver;
    pointDown = null;
    constructor(canvas) {
        this.canvas = canvas;
        const gl = canvas.getContext('webgl2', { antialias: true, preserveDrawingBuffer: true, alpha: false });
        this.gl = gl;
        if (!gl) {
            this.software = canvas.getContext('2d', { alpha: false });
            if (!this.software)
                throw new Error('No canvas renderer is available; use the saved PNG renders.');
            this.rendererName = 'Canvas2D technical projection · not a Blender render';
        }
        if (gl) {
            function shader(type, source) { const s = gl.createShader(type); gl.shaderSource(s, source); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS))
                throw new Error(gl.getShaderInfoLog(s) || 'Shader error'); return s; }
            const p = gl.createProgram(), vs = shader(gl.VERTEX_SHADER, vertex), fs = shader(gl.FRAGMENT_SHADER, fragment);
            gl.attachShader(p, vs);
            gl.attachShader(p, fs);
            gl.linkProgram(p);
            gl.deleteShader(vs);
            gl.deleteShader(fs);
            if (!gl.getProgramParameter(p, gl.LINK_STATUS))
                throw new Error('Viewer shader link failed');
            this.program = p;
        }
        canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); this.onChange(); });
        this.resizeObserver = new ResizeObserver(() => this.draw());
        this.resizeObserver.observe(canvas);
        canvas.addEventListener('pointerdown', e => { canvas.focus(); canvas.setPointerCapture(e.pointerId); this.pointDown = { x: e.clientX, y: e.clientY, yaw: this.camera.yaw, pitch: this.camera.pitch, target: [...this.camera.target], button: e.button }; });
        canvas.addEventListener('pointermove', e => { const d = this.pointDown; if (!d)
            return; const dx = e.clientX - d.x, dy = e.clientY - d.y; if (d.button === 2 || e.shiftKey) {
            const amount = this.camera.distance * .0013;
            this.camera.target = [d.target[0] - dx * amount * Math.cos(this.camera.yaw), d.target[1] + dy * amount, d.target[2] + dx * amount * Math.sin(this.camera.yaw)];
        }
        else {
            this.camera.yaw = d.yaw - dx * .007;
            this.camera.pitch = Math.max(-1.45, Math.min(1.45, d.pitch + dy * .007));
        } this.draw(); });
        canvas.addEventListener('pointerup', e => { const d = this.pointDown; this.pointDown = null; if (d && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 5 && d.button === 0) {
            const hit = this.pick(e.clientX, e.clientY);
            this.selected = hit?.id || null;
            this.onSelect(this.selected, hit?.point || null);
            this.draw();
        } });
        canvas.addEventListener('pointercancel', () => this.pointDown = null);
        canvas.addEventListener('contextmenu', e => e.preventDefault());
        canvas.addEventListener('wheel', e => { e.preventDefault(); this.camera.distance = Math.max(this.size * .18, Math.min(this.size * 15, this.camera.distance * Math.exp(e.deltaY * .001))); this.draw(); }, { passive: false });
        canvas.addEventListener('keydown', e => { let handled = true; if (e.key === 'ArrowLeft')
            this.camera.yaw -= .12;
        else if (e.key === 'ArrowRight')
            this.camera.yaw += .12;
        else if (e.key === 'ArrowUp')
            this.camera.pitch = Math.min(1.45, this.camera.pitch + .10);
        else if (e.key === 'ArrowDown')
            this.camera.pitch = Math.max(-1.45, this.camera.pitch - .10);
        else if (e.key === '+' || e.key === '=')
            this.camera.distance = Math.max(this.size * .18, this.camera.distance * .9);
        else if (e.key === '-')
            this.camera.distance = Math.min(this.size * 15, this.camera.distance * 1.1);
        else if (e.key === 'Home')
            this.fit();
        else
            handled = false; if (handled) {
            e.preventDefault();
            this.draw();
        } });
    }
    load(buffer) { this.clear(); const gl = this.gl; for (const mesh of parseGLB(buffer)) {
        if (!gl) {
            if (mesh.indices.length > 60000)
                throw new Error('Software preview limit exceeded; use WebGL or Blender PNGs.');
            this.meshes.push({ ...mesh, vao: null, ebo: null, lines: null, lineCount: 0, buffers: [] });
            continue;
        }
        const vao = gl.createVertexArray();
        gl.bindVertexArray(vao);
        const buffers = [];
        [mesh.positions, mesh.normals].forEach((data, i) => { const b = gl.createBuffer(); buffers.push(b); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW); gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 0, 0); });
        const ebo = gl.createBuffer(), lines = gl.createBuffer();
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ebo);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, mesh.indices, gl.STATIC_DRAW);
        const li = [];
        for (let i = 0; i < mesh.indices.length; i += 3) {
            const a = mesh.indices[i], b = mesh.indices[i + 1], c = mesh.indices[i + 2];
            li.push(a, b, b, c, c, a);
        }
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, lines);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(li), gl.STATIC_DRAW);
        this.meshes.push({ ...mesh, vao, ebo, lines, lineCount: li.length, buffers });
    } this.fit(); this.draw(); }
    fit() { if (!this.meshes.length)
        return; const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity]; for (const m of this.meshes)
        for (let i = 0; i < m.positions.length; i++) {
            const k = i % 3;
            lo[k] = Math.min(lo[k], m.positions[i]);
            hi[k] = Math.max(hi[k], m.positions[i]);
        } this.size = Math.max(...hi.map((x, i) => x - lo[i])); this.camera = { yaw: .65, pitch: .32, distance: this.size * 2.5, target: lo.map((x, i) => (x + hi[i]) / 2) }; }
    view(name) { if (name === 'perspective') {
        this.fit();
    }
    else {
        this.camera.yaw = name === 'side' ? Math.PI / 2 : 0;
        this.camera.pitch = name === 'top' ? 1.45 : .05;
    } this.draw(); }
    getCamera() { return structuredClone(this.camera); }
    setCamera(camera) { this.camera = structuredClone(camera); this.draw(); }
    select(id) { this.selected = id; this.draw(); }
    center(id) { return this.meshes.find(m => m.id === id)?.center || null; }
    draw() { const gl = this.gl, w = this.canvas.clientWidth, h = this.canvas.clientHeight; if (!w || !h || gl?.isContextLost())
        return; const ratio = Math.min(devicePixelRatio || 1, 2); const dw = Math.round(w * ratio), dh = Math.round(h * ratio); if (this.canvas.width !== dw || this.canvas.height !== dh) {
        this.canvas.width = dw;
        this.canvas.height = dh;
    } const c = this.camera; const eye = add(c.target, [c.distance * Math.cos(c.pitch) * Math.sin(c.yaw), c.distance * Math.sin(c.pitch), c.distance * Math.cos(c.pitch) * Math.cos(c.yaw)]); this.mvp = mul(perspective(w / h, Math.max(this.size * .001, .0001), this.size * 100), lookAt(eye, c.target)); if (!gl) {
        this.drawSoftware();
        this.onChange();
        return;
    } gl.viewport(0, 0, dw, dh); gl.clearColor(.047, .062, .078, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.enable(gl.DEPTH_TEST); gl.disable(gl.CULL_FACE); gl.useProgram(this.program); gl.uniformMatrix4fv(gl.getUniformLocation(this.program, 'mvp'), false, new Float32Array(this.mvp)); for (const mesh of this.meshes) {
        if (this.isolate && this.selected && mesh.id !== this.selected)
            continue;
        gl.bindVertexArray(mesh.vao);
        gl.uniform3fv(gl.getUniformLocation(this.program, 'base'), mesh.color);
        gl.uniform1f(gl.getUniformLocation(this.program, 'selected'), mesh.id === this.selected ? 1 : 0);
        gl.uniform1f(gl.getUniformLocation(this.program, 'line'), this.wireframe ? 1 : 0);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.wireframe ? mesh.lines : mesh.ebo);
        gl.drawElements(this.wireframe ? gl.LINES : gl.TRIANGLES, this.wireframe ? mesh.lineCount : mesh.indices.length, gl.UNSIGNED_INT, 0);
    } gl.bindVertexArray(null); this.onChange(); }
    drawSoftware() {
        // Bounded CPU technical projection, not a substitute for Blender/PBR output.
        // Shares the same decoded geometry, transforms, IDs, camera and ray picker.
        const c = this.software;
        c.fillStyle = '#0c1014';
        c.fillRect(0, 0, this.canvas.width, this.canvas.height);
        const faces = [];
        for (const mesh of this.meshes) {
            if (this.isolate && this.selected && mesh.id !== this.selected)
                continue;
            const projected = [];
            for (let i = 0; i < mesh.positions.length; i += 3)
                projected.push(transform(this.mvp, [mesh.positions[i], mesh.positions[i + 1], mesh.positions[i + 2]]));
            for (let i = 0; i < mesh.indices.length; i += 3) {
                const ids = [mesh.indices[i], mesh.indices[i + 1], mesh.indices[i + 2]], p = ids.map(k => projected[k]);
                if (p.some(v => !v.every(Number.isFinite) || v[2] < -1 || v[2] > 1))
                    continue;
                const ni = ids[0] * 3, n = norm([mesh.normals[ni], mesh.normals[ni + 1], mesh.normals[ni + 2]]), light = .30 + .63 * Math.abs(dot(n, norm([-.6, .9, .8]))), sel = mesh.id === this.selected;
                const color = mesh.color.map((v, k) => Math.round(Math.pow(Math.max(0, v * light + (sel ? [.12, .055, 0][k] : 0)), 1 / 2.2) * 255));
                faces.push({ p, depth: p.reduce((a, v) => a + v[2], 0) / 3, color: `rgb(${color.join(',')})`, selected: sel });
            }
        }
        faces.sort((a, b) => b.depth - a.depth);
        c.lineWidth = Math.min(devicePixelRatio || 1, 2) * .65;
        for (const f of faces) {
            c.beginPath();
            f.p.forEach((p, i) => { const x = (p[0] + 1) * this.canvas.width / 2, y = (1 - p[1]) * this.canvas.height / 2; i ? c.lineTo(x, y) : c.moveTo(x, y); });
            c.closePath();
            if (!this.wireframe) {
                c.fillStyle = f.color;
                c.fill();
            }
            else {
                c.strokeStyle = f.selected ? '#e5b46d' : '#7d8c9c';
                c.stroke();
            }
        }
    }
    screen(point) { if (!this.mvp.length)
        return { x: 0, y: 0, visible: false }; const p = transform(this.mvp, point); return { x: (p[0] + 1) * this.canvas.width / 2, y: (1 - p[1]) * this.canvas.height / 2, visible: Math.abs(p[0]) <= 1 && Math.abs(p[1]) <= 1 && p[2] >= -1 && p[2] <= 1 }; }
    pick(x, y) { if (!this.mvp.length)
        return null; const r = this.canvas.getBoundingClientRect(), xx = 2 * (x - r.left) / r.width - 1, yy = 1 - 2 * (y - r.top) / r.height, inv = inverse(this.mvp), origin = transform(inv, [xx, yy, -1]), dir = norm(sub(transform(inv, [xx, yy, 1]), origin)); let nearest = Infinity, id = null; for (const mesh of this.meshes) {
        if (this.isolate && this.selected && mesh.id !== this.selected)
            continue;
        const p = mesh.positions, ix = mesh.indices;
        for (let i = 0; i < ix.length; i += 3) {
            const tri = [ix[i], ix[i + 1], ix[i + 2]].map(k => [p[k * 3], p[k * 3 + 1], p[k * 3 + 2]]);
            const t = intersect(origin, dir, ...tri);
            if (t !== null && t < nearest) {
                nearest = t;
                id = mesh.id;
            }
        }
    } return id ? { id, point: add(origin, scale(dir, nearest)) } : null; }
    clear() { const gl = this.gl; if (!gl) {
        this.meshes = [];
        return;
    } for (const mesh of this.meshes) {
        gl.deleteVertexArray(mesh.vao);
        for (const b of [...mesh.buffers, mesh.ebo, mesh.lines])
            gl.deleteBuffer(b);
    } this.meshes = []; }
    dispose() { this.resizeObserver.disconnect(); this.clear(); if (this.gl && this.program)
        this.gl.deleteProgram(this.program); }
}
