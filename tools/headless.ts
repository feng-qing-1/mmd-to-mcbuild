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

        for (const format of formats) {
            const exportResult = await worker.export({ exporter: format } as typeof headlessConfig.export);
            StatusHandler.Get.dump().clear();
            const files = exportResult.files;
            if (files.type === 'single') {
                // extension 自带前导点（如 '.litematic'）
                const outPath = PathUtil.join(outputDir, parsedImport.name + files.extension);
                fs.writeFileSync(outPath, files.content);
                LOG_MAJOR(`Written: ${outPath}`);
            } else {
                for (const region of files.regions) {
                    const outPath = PathUtil.join(outputDir, parsedImport.name + '_' + region.name + files.extension);
                    fs.writeFileSync(outPath, region.content);
                    LOG_MAJOR(`Written: ${outPath}`);
                }
            }
        }
        TIME_END('[TIMER] Exporter');
    }
}
