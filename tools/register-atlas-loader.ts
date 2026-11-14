/**
 * [2026-10-31] mmd-to-mcbuild 改造：
 * Node 环境没有 webpack 的 .atlas loader，这里注册 require 钩子按 JSON 解析。
 * 必须在所有其他 import 之前执行（CJS emit 下 import 按顺序求值）。
 */
import * as fs from 'fs';

// .atlas 在浏览器版由 raw-loader 转成 JSON 字符串（src/atlas.ts 自己 JSON.parse），
// Node 下等价返回文件原文，不预解析。
// eslint-disable-next-line @typescript-eslint/no-explicit-any
(require as any).extensions['.atlas'] = (module: { exports: string }, filename: string) => {
    module.exports = fs.readFileSync(filename, 'utf8');
};

// PNG 在浏览器版由 url-loader 转成 URL 字符串；Node 下等价返回绝对路径。
// headless 模式不做 WebGL 渲染，只要求模块能加载。
// eslint-disable-next-line @typescript-eslint/no-explicit-any
(require as any).extensions['.png'] = (module: { exports: string }, filename: string) => {
    module.exports = filename;
};

// GLSL 着色器在浏览器版由 raw-loader 转成源码字符串；Node 下直接读文本。
for (const ext of ['.fs', '.vs'] as const) {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (require as any).extensions[ext] = (module: { exports: string }, filename: string) => {
        module.exports = fs.readFileSync(filename, 'utf8');
    };
}

/**
 * [2026-10-31] 最小 FileReader polyfill：loaders.gl（GLB 导入）在解析 Blob 时
 * 会用浏览器 FileReader。Node 22 没有 FileReader，这里补一个够用的实现。
 */
if (typeof (globalThis as Record<string, unknown>).FileReader === 'undefined') {
    class NodeFileReader {
        public result: string | ArrayBuffer | null = null;
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        public onload: ((event: any) => void) | null = null;
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        public onerror: ((event: any) => void) | null = null;

        public readAsDataURL(blob: Blob): void {
            blob.slice().arrayBuffer().then((buf) => {
                const base64 = Buffer.from(buf).toString('base64');
                this.result = `data:application/octet-stream;base64,${base64}`;
                this.onload?.({ target: this });
            }).catch((err) => this.onerror?.(err));
        }

        public readAsArrayBuffer(blob: Blob): void {
            blob.slice().arrayBuffer().then((buf) => {
                this.result = buf;
                this.onload?.({ target: this });
            }).catch((err) => this.onerror?.(err));
        }

        public readAsText(blob: Blob): void {
            blob.slice().arrayBuffer().then((buf) => {
                this.result = Buffer.from(buf).toString('utf8');
                this.onload?.({ target: this });
            }).catch((err) => this.onerror?.(err));
        }
    }
    (globalThis as Record<string, unknown>).FileReader = NodeFileReader;
}
