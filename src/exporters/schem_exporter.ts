import { NBT, TagType } from 'prismarine-nbt';

import { BlockMesh } from '../block_mesh';
import { AppConstants } from '../constants';
import { AppUtil } from '../util';
import { ASSERT } from '../util/error_util';
import { LOG } from '../util/log_util';
import { saveNBT } from '../util/nbt_util';
import { Vector3 } from '../vector';
import { IExporter, TStructureExport } from './base_exporter';

/**
 * [2026-12-12] mmd-to-mcbuild：虚拟字节数组。
 * protodef 的 byteArray 逐项调用 writeInt8，要求元素是 -128~127 的有符号值；
 * 而我们把 varint 结果存在 Buffer 里（读出是无符号 0~255）。这里按需转成有符号返回，
 * 既不额外复制一份 number[]（2048 格时要 19GB+），也不改变写进文件的字节。
 */
function createVirtualByteArray(count: number, reader: (index: number) => number): number[] {
    const target: { length: number, [key: string]: any } = { length: count };

    return new Proxy(target, {
        get(obj, prop) {
            if (prop === 'length') {
                return count;
            }

            if (typeof prop === 'string') {
                const index = Number(prop);
                if (Number.isInteger(index) && index >= 0 && index < count && String(index) === prop) {
                    return reader(index);
                }
            }

            return obj[prop as any];
        },
    }) as unknown as number[];
}

export class SchemExporter extends IExporter {
    private static SCHEMA_VERSION = 2;

    public override getFormatFilter() {
        return {
            name: 'Sponge Schematic',
            extension: 'schem',
        };
    }

    public override export(blockMesh: BlockMesh): TStructureExport {
        const bounds = blockMesh.getVoxelMesh().getBounds();
        const sizeVector = bounds.getDimensions().add(1);

        // https://github.com/SpongePowered/Schematic-Specification/blob/master/versions/schematic-3.md#paletteObject
        // const blockMapping: BlockMapping = {};
        const blockMapping: {[name: string]: { type: TagType, value: any }} = {
            'minecraft:air': { type: TagType.Int, value: 0 },
        };

        let blockIndex = 1;
        for (const blockName of blockMesh.getBlockPalette()) {
            const namespacedBlockName = AppUtil.Text.namespaceBlock(blockName);

            blockMapping[namespacedBlockName] = { type: TagType.Int, value: blockIndex };
            ++blockIndex;
        }
        LOG(blockMapping);

        // const paletteObject = SchemExporter._createBlockStatePalette(blockMapping);
        const volume = sizeVector.x * sizeVector.y * sizeVector.z;

        // [2026-12-12] 快速失败：每方块至少占 1 字节，体积本身超过 2GB 就没有任何可能。
        // 放在分配 TypedArray 之前，避免白白吃掉 2.4GB 内存和十几分钟。
        if (volume > 0x7FFFFFFF) {
            throw new Error(
                `体积过大：${sizeVector.x}×${sizeVector.y}×${sizeVector.z} = ${volume} 格，`
                + '已超过 schem 格式 2 GB 数据上限。请改用 litematic，或降低目标高度（当前上限 1024 格）。',
            );
        }

        // [2026-12-12] mmd-to-mcbuild：原来用 new Array<number>(体积).fill(0)，
        // 2048 格高时体积≈2.4e9，普通 JS 数组要 20GB 以上堆内存（1024 的 schem 就这样 OOM）。
        // 改用定长 TypedArray，默认值即 0（air），无需 fill。
        const BlockDataArray = blockIndex <= 0x100
            ? Uint8Array
            : blockIndex <= 0x10000
                ? Uint16Array
                : Uint32Array;
        const blockData = new BlockDataArray(volume);

        for (const block of blockMesh.getBlocks()) {
            const indexVector = Vector3.sub(block.voxel.position, bounds.min);
            const bufferIndex = SchemExporter._getBufferIndex(sizeVector, indexVector);
            const namespacedBlockName = AppUtil.Text.namespaceBlock(block.blockInfo.name);
            blockData[bufferIndex] = blockMapping[namespacedBlockName].value;
        }

        // [2026-12-12] 同上：varint 结果改为直接写进 Buffer，先扫一遍算精确长度再分配，
        // 避免 new Array<number> 累积 2.4e9 个元素把堆撑爆。
        let totalEncodedBytes = 0;
        for (let i = 0; i < blockData.length; ++i) {
            const id = blockData[i];
            totalEncodedBytes += id < 0x80 ? 1 : id < 0x4000 ? 2 : id < 0x200000 ? 3 : 4;
        }

        // [2026-12-12] schem 的 BlockData 是 ByteArray，长度字段为 32 位有符号整数，
        // 最多 2GB。高度上限虽已回退到 1024（varint 约 0.5GB，安全），但这层保护保留：
        // 一旦上限再被调高，这里要在写文件之前给出可读错误，而不是写到一半崩在长度字段。
        const MAX_BLOCK_DATA_BYTES = 0x7FFFFFFF;
        if (totalEncodedBytes > MAX_BLOCK_DATA_BYTES) {
            throw new Error(
                `体积过大：schem 的方块数据需 ${(totalEncodedBytes / 1024 / 1024 / 1024).toFixed(2)} GB，`
                + '超过该格式 2 GB 上限。请改用 litematic，或降低目标高度（当前上限 1024 格）。',
            );
        }

        const blockEncoding = Buffer.allocUnsafe(totalEncodedBytes);
        let encodedOffset = 0;

        for (let i = 0; i < blockData.length; ++i) {
            let id = blockData[i];

            while ((id & -128) != 0) {
                blockEncoding[encodedOffset++] = (id & 127) | 128;
                id >>>= 7;
            }
            blockEncoding[encodedOffset++] = id;
        }

        ASSERT(encodedOffset === totalEncodedBytes, `Schem block encoding length mismatch: ${encodedOffset} != ${totalEncodedBytes}`);

        // 有符号视图：Buffer 读出的是 0~255，protodef 要求 -128~127（等价于原 MathUtil.int8）
        const signedBlockData = createVirtualByteArray(totalEncodedBytes, (i) => {
            const byte = blockEncoding[i];
            return byte > 127 ? byte - 256 : byte;
        });

        const nbt: NBT = {
            type: TagType.Compound,
            name: 'Schematic',
            value: {
                Version: { type: TagType.Int, value: SchemExporter.SCHEMA_VERSION },
                DataVersion: { type: TagType.Int, value: AppConstants.DATA_VERSION },
                Width: { type: TagType.Short, value: sizeVector.x },
                Height: { type: TagType.Short, value: sizeVector.y },
                Length: { type: TagType.Short, value: sizeVector.z },
                PaletteMax: { type: TagType.Int, value: blockIndex },
                Palette: { type: TagType.Compound, value: blockMapping },
                // [2026-12-12] 用虚拟有符号视图替代实打实的 number[]：2048 格时
                // varint 长度可达数十亿字节，真正的 number[] 会占 19GB+ 堆内存。
                BlockData: { type: TagType.ByteArray, value: signedBlockData },
            },
        };

        return { type: 'single', extension: '.schem', content: saveNBT(nbt) };
    }

    private static _getBufferIndex(dimensions: Vector3, vec: Vector3) {
        return vec.x + (vec.z * dimensions.x) + (vec.y * dimensions.x * dimensions.z);
    }
}
