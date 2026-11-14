import * as fs from 'fs';
import * as path from 'path';
import { PALETTE_ALL_RELEASE } from '../res/palettes/all';
import { ColourSpace } from '../src/util';
import { Vector3 } from '../src/vector';
import { THeadlessConfig } from './headless';

/**
 * Headless 模式下 File 对象需要真实内容（浏览器里是用户上传的文件）。
 * 这里用 fs 读磁盘文件内容构造 File，路径作为 file.name 供导入器识别扩展名。
 * [2026-10-31] mmd-to-mcbuild 改造：原版示例是空 File，Node 下拿不到内容。
 */
function fileFromDisk(filePath: string): File {
    const absPath = path.resolve(__dirname, filePath);
    const content = fs.readFileSync(absPath);
    return new File([content], absPath);
}

export const headlessConfig: THeadlessConfig = {
    import: {
        file: fileFromDisk('E:/minecraft_资源/mmd模型/知更鸟爱心姿势.glb'),
        rotation: new Vector3(0, 0, 0),
    },
    voxelise: {
        constraintAxis: 'y',
        voxeliser: 'bvh-ray',
        size: 380, // [2026-10-31] 用户要求继续放大：380 格（世界高度上限 -64~319 内刚好容纳）
        useMultisampleColouring: false,
        voxelOverlapRule: 'average',
        enableAmbientOcclusion: false, // Only want true if exporting to .obj
    },
    assign: {
        textureAtlas: 'vanilla', // Must be an atlas name that exists in /resources/atlases
        blockPalette: PALETTE_ALL_RELEASE, // Must be a palette name that exists in /resources/palettes
        dithering: 'ordered',
        ditheringMagnitude: 32,
        colourSpace: ColourSpace.RGB,
        fallable: 'replace-falling',
        resolution: 32,
        calculateLighting: false,
        lightThreshold: 0,
        contextualAveraging: true,
        errorWeight: 0.0,
    },
    export: {
        exporter: 'litematic', // 'schematic' / 'litematic',
    },
    debug: {
        showLogs: true,
        showWarnings: true,
        showTimings: true,
    },
};
