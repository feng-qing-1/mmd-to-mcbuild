import './register-atlas-loader';
import * as fs from 'fs';
import * as path from 'path';
import { LOG_MAJOR } from '../src/util/log_util';
import { AppPaths, PathUtil } from '../src/util/path_util';
import { runHeadless } from './headless';
import { headlessConfig } from './headless-config';

/**
 * [M3] mmd-to-mcbuild 接口：支持环境变量覆盖输入与高度
 *   OTS_INPUT   —— 模型文件路径（.glb/.obj）
 *   OTS_HEIGHT  —— 体素化目标高度（格数）
 */
function envOverride(): void {
    const input = process.env.OTS_INPUT;
    if (input) {
        const content = fs.readFileSync(input);
        headlessConfig.import.file = new File([content], path.resolve(input));
        LOG_MAJOR(`[OTS_INPUT] ${input}`);
    }
    const height = process.env.OTS_HEIGHT;
    if (height && /^\d+$/.test(height)) {
        headlessConfig.voxelise.size = parseInt(height, 10);
        LOG_MAJOR(`[OTS_HEIGHT] ${height}`);
    }
    // [2026-11-20] mmd-to-mcbuild：抖动强度覆盖（治"蓝白块交错很杂"）
    const ditherMag = process.env.OTS_DITHER_MAG;
    if (ditherMag && /^\d+(\.\d+)?$/.test(ditherMag)) {
        headlessConfig.assign.ditheringMagnitude = parseFloat(ditherMag);
        LOG_MAJOR(`[OTS_DITHER_MAG] ${ditherMag}`);
    }
    // [2026-11-20] mmd-to-mcbuild：AO 环境光遮蔽开关（OTS_AO=1 开启，治"平"）
    if (process.env.OTS_AO === '1') {
        headlessConfig.voxelise.enableAmbientOcclusion = true;
        LOG_MAJOR('[OTS_AO] ambient occlusion enabled');
    }
    // [2026-11-20] mmd-to-mcbuild：邻域感知配块权重（治孤立"奇怪色块"）
    const errW = process.env.OTS_ERROR_WEIGHT;
    if (errW && /^\d+(\.\d+)?$/.test(errW)) {
        headlessConfig.assign.errorWeight = parseFloat(errW);
        LOG_MAJOR(`[OTS_ERROR_WEIGHT] ${errW}`);
    }
    // [2026-11-20] mmd-to-mcbuild：多重采样取色（更平滑的贴图取样）
    if (process.env.OTS_MULTISAMPLE === '1') {
        headlessConfig.voxelise.useMultisampleColouring = true;
        LOG_MAJOR('[OTS_MULTISAMPLE] enabled');
    }
}

void async function main() {
    AppPaths.Get.setBaseDir(PathUtil.join(__dirname, '../..'));

    envOverride();

    await runHeadless(headlessConfig);

    LOG_MAJOR('\nFinished!');
}();
