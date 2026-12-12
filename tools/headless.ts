import * as fs from 'fs';
import * as path from 'path';
import { StatusHandler } from '../src/status';
import { LOG_MAJOR, Logger, TIME_END, TIME_START } from '../src/util/log_util';
import { AppPaths, PathUtil } from '../src/util/path_util';
import { WorkerClient } from '../src/worker_client';
import { AssignParams, ExportParams, ImportParams, VoxeliseParams } from '../src/worker_types';

export type THeadlessConfig = {
    import: ImportParams.Input,
    voxelise: VoxeliseParams.Input,
    assign: AssignParams.Input,
    export: ExportParams.Input,
    debug: {
        showLogs: boolean,
        showWarnings: boolean,
        showTimings: boolean,
    }
}

export async function runHeadless(headlessConfig: THeadlessConfig) {
    if (headlessConfig.debug.showLogs) {
        Logger.Get.enableLOGMAJOR();
    }
    if (headlessConfig.debug.showWarnings) {
        Logger.Get.enableLOGWARN();
    }
    if (headlessConfig.debug.showTimings) {
        Logger.Get.enableLOGTIME();
    }

    const worker = WorkerClient.Get;
    {
        TIME_START('[TIMER] Importer');
        LOG_MAJOR('\nImporting...');
        // [2026-10-31] mmd-to-mcbuild 修复：import/voxelise/assign/export 均为 async，
        // 原版未 await 导致后续阶段在导入完成前执行（_loadedMesh 为 undefined）。
        await worker.import(headlessConfig.import);
        StatusHandler.Get.dump().clear();
        TIME_END('[TIMER] Importer');
    }
    {
        TIME_START('[TIMER] Voxeliser');
        LOG_MAJOR('\nVoxelising...');
        await worker.voxelise(headlessConfig.voxelise);
        StatusHandler.Get.dump().clear();
        TIME_END('[TIMER] Voxeliser');
    }
    {
        TIME_START('[TIMER] Assigner');
        LOG_MAJOR('\nAssigning...');
        await worker.assign(headlessConfig.assign);
        StatusHandler.Get.dump().clear();
        TIME_END('[TIMER] Assigner');
    }
    {
        TIME_START('[TIMER] Exporter');
        LOG_MAJOR('\nExporting...');

        /**
         * The OBJExporter is unique in that it uses the actual render buffer used by WebGL
         * to create its data, in headless mode this render buffer is not created so we must
         * generate it manually
         */
        {
            let result;
            do {
                result = worker.renderChunkedVoxelMesh({
                    enableAmbientOcclusion: headlessConfig.voxelise.enableAmbientOcclusion,
                    desiredHeight: headlessConfig.voxelise.size,
                });
            } while (result.moreVoxelsToBuffer);
        }

        /**
         * [M3] mmd-to-mcbuild：支持多格式导出，环境变量 OTS_FORMATS 逗号分隔
         * （如 "litematic,schem"），默认 litematic。同一 BlockMesh 导出多种格式。
         */
        const formats = (process.env.OTS_FORMATS || 'litematic')
            .split(',').map((f) => f.trim()).filter(Boolean);
        const parsedImport = path.parse(headlessConfig.import.file.name);
        const outputDir = PathUtil.join(AppPaths.Get.base, 'exports');
        fs.mkdirSync(outputDir, { recursive: true });

        /**
         * [2026-12-12] 同名产物不再覆盖：目标已存在则依次尝试 _2 / _3 … 后缀。
         * 起因：输出目录固定、文件名由模型名决定，重跑同一模型（换帧/换颜色/做回归）
         * 会静默覆盖上一次的成果，且不可逆。用户选定「仅冲突时加序号」方案。
         */
        const uniquePath = (fileName: string, extension: string) => {
            let candidate = PathUtil.join(outputDir, fileName + extension);
            let i = 2;
            while (fs.existsSync(candidate)) {
                candidate = PathUtil.join(outputDir, `${fileName}_${i}${extension}`);
                i += 1;
            }
            return candidate;
        };

        for (const format of formats) {
            // [2026-12-12] 每种格式独立兜底：schem 的方块数据长度是 32 位整数，
            // 体积超限时注定写不出来，不应该拖垮整个转换（litematic 是好的）。
            try {
                const exportResult = await worker.export({ exporter: format } as typeof headlessConfig.export);
                StatusHandler.Get.dump().clear();
                const files = exportResult.files;
                if (files.type === 'single') {
                    // extension 自带前导点（如 '.litematic'）
                    const outPath = uniquePath(parsedImport.name, files.extension);
                    fs.writeFileSync(outPath, files.content);
                    LOG_MAJOR(`Written: ${outPath}`);
                } else {
                    for (const region of files.regions) {
                        const outPath = uniquePath(`${parsedImport.name}_${region.name}`, files.extension);
                        fs.writeFileSync(outPath, region.content);
                        LOG_MAJOR(`Written: ${outPath}`);
                    }
                }
            } catch (error: any) {
                LOG_MAJOR(`[跳过] ${format} 格式导出失败：${error?.message ?? error}`);
                LOG_MAJOR(`[跳过] 其余格式不受影响；如需该格式请降低目标高度`);
            }
        }
        TIME_END('[TIMER] Exporter');
    }
}
