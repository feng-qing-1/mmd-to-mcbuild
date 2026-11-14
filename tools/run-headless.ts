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
}

void async function main() {
    AppPaths.Get.setBaseDir(PathUtil.join(__dirname, '../..'));

    envOverride();

    await runHeadless(headlessConfig);

    LOG_MAJOR('\nFinished!');
}();
