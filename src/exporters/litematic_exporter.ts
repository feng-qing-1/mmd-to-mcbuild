import { NBT, TagType } from 'prismarine-nbt';

import { BlockMesh } from '../block_mesh';
import { AppConstants } from '../constants';
import { ceilToNearest } from '../math';
import { AppTypes } from '../util';
import { ASSERT } from '../util/error_util';
import { saveNBT } from '../util/nbt_util';
import { Vector3 } from '../vector';
import { IExporter, TStructureExport } from './base_exporter';
import { save } from '@loaders.gl/core';

type BlockID = number;
type long = [number, number];
type BlockMapping = Map<AppTypes.TNamespacedBlockName, BlockID>;

/**
 * [2026-12-12] mmd-to-mcbuild：大体积导出的方块缓冲类型。
 * 按调色板容量选最窄的定长数组：2048 格高（体积≈2.4e9）时，
 * Uint32Array 需 9.6GB，Uint8Array 仅 2.4GB。原先固定 Uint32Array 是 2048 失败主因之一。
 */
type TBlockBuffer = Uint8Array | Uint16Array | Uint32Array;

/**
 * [2026-12-12] mmd-to-mcbuild：虚拟长数组。
 * prismarine-nbt 序列化 longArray 时只读取 `.length` 和 `value[i]`，
 * 因此无需真的构造 3 亿个 [high, low] 小对象（那会占用 20~30GB V8 堆）。
 * 这里用 Proxy 按需现算，并复用同一个二元组，写入过程中零额外分配。
 */
function createVirtualLongArray(count: number, reader: (index: number, out: long) => void): long[] {
    const reused: long = [0, 0];
    const target: { length: number, [key: string]: any } = { length: count };

    return new Proxy(target, {
        get(obj, prop) {
            if (prop === 'length') {
                return count;
            }

            if (typeof prop === 'string') {
                const index = Number(prop);
                // 排除 'foo'、'-1'、'1.5' 之类的非索引访问
                if (Number.isInteger(index) && index >= 0 && index < count && String(index) === prop) {
                    reader(index, reused);
                    return reused;
                }
            }

            return obj[prop as any];
        },
    }) as unknown as long[];
}

export class Litematic extends IExporter {
    public override getFormatFilter() {
        return {
            name: 'Litematic',
            extension: 'litematic',
        };
    }

    public override export(blockMesh: BlockMesh): TStructureExport {
        const nbt = this._convertToNBT(blockMesh);
        return { type: 'single', extension: '.litematic', content: saveNBT(nbt) };
    }

    /**
     * Create a mapping from block names to their respecitve index in the block state palette.
     */
    private _createBlockMapping(blockMesh: BlockMesh): BlockMapping {
        const blockMapping: BlockMapping = new Map();
        blockMapping.set('minecraft:air', 0);

        blockMesh.getBlockPalette().forEach((blockName, index) => {
            blockMapping.set(blockName, index + 1);
        });

        return blockMapping;
    }

    /**
     * Pack the blocks into a buffer that's the dimensions of the block mesh.
     */
    private _createBlockBuffer(blockMesh: BlockMesh, blockMapping: BlockMapping): TBlockBuffer {
        const bounds = blockMesh.getVoxelMesh()?.getBounds();
        const sizeVector = Vector3.sub(bounds.max, bounds.min).add(1);

        const volume = sizeVector.x * sizeVector.y * sizeVector.z;

        // [2026-12-12] 按调色板容量选最窄类型：方块索引最大就是 blockMapping.size - 1
        const buffer: TBlockBuffer = blockMapping.size <= 0x100
            ? new Uint8Array(volume)
            : blockMapping.size <= 0x10000
                ? new Uint16Array(volume)
                : new Uint32Array(volume);

        blockMesh.getBlocks().forEach((block) => {
            const indexVector = Vector3.sub(block.voxel.position, bounds.min);
            const bufferIndex = (sizeVector.z * sizeVector.x * indexVector.y) + (sizeVector.x * indexVector.z) + indexVector.x; // XZY ordering

            const mappingIndex = blockMapping.get(block.blockInfo.name);
            ASSERT(mappingIndex !== undefined, 'Invalid mapping index');

            buffer[bufferIndex] = mappingIndex;
        });

        return buffer;
    }

    private _createBlockStates(blockMesh: BlockMesh, blockMapping: BlockMapping) {
        const buffer = this._encodeBlockBuffer(blockMesh, blockMapping);

        const numBytes = buffer.length;
        const numBits = numBytes * 8;
        const numLongs = Math.ceil(numBits / 64);

        // [2026-12-12] 原来这里是 new Array<long>(numLongs) 再逐个 push [left, right]，
        // 2048 格高时 numLongs≈3 亿，小数组对象会吃掉 20~30GB V8 堆导致 OOM。
        // 改为虚拟长数组：按 long 索引从 buffer 尾部倒着读 8 个字节现算（与原实现逐字节等价）。
        return createVirtualLongArray(numLongs, (index, out) => {
            // 原实现第 k 个 long 对应 i = numBits - 64k，字节区间 [numBytes - 8k - 8, numBytes - 8k)
            const base = numBytes - (index * 8) - 8;

            out[0] = ((buffer[base] << 24) | (buffer[base + 1] << 16) | (buffer[base + 2] << 8) | buffer[base + 3]) | 0;
            out[1] = ((buffer[base + 4] << 24) | (buffer[base + 5] << 16) | (buffer[base + 6] << 8) | buffer[base + 7]) | 0;
        });
    }

    private _encodeBlockBuffer(blockMesh: BlockMesh, blockMapping: BlockMapping) {
        const blockBuffer = this._createBlockBuffer(blockMesh, blockMapping);

        const paletteSize = blockMapping.size;
        // [2026-12-12] 修正 stride 计算：Litematica / litemapy 都按 ceil(log2(调色板大小)) 计算，
        // 下限 2 bit。原实现用 log2(size - 1)，当调色板大小刚好是 2^k + 1 时会少算一位，
        // 导出的文件被 Litematica 判为 "long array length does not match"（大场景调色板更容易撞上）。
        const stride = Math.max(2, Math.ceil(Math.log2(paletteSize)));
        ASSERT(stride >= 1, `Stride too small: ${stride}`);

        const expectedLengthBits = blockBuffer.length * stride;
        const requiredLengthBits = ceilToNearest(expectedLengthBits, 64);
        const startOffsetBits = requiredLengthBits - expectedLengthBits;

        const requiredLengthBytes = requiredLengthBits / 8;
        const buffer = Buffer.alloc(requiredLengthBytes);

        // Write first few offset bits
        const fullBytesToWrite = Math.floor(startOffsetBits / 8);
        for (let i = 0; i < fullBytesToWrite; ++i) {
            buffer[i] = 0;
        }

        const remainingBitsToWrite = startOffsetBits - (fullBytesToWrite * 8);
        let currentByte = 0;
        let bitsWrittenToByte = remainingBitsToWrite;
        let nextBufferWriteIndex = fullBytesToWrite;

        for (let i = blockBuffer.length - 1; i >= 0; --i) {
            for (let j = 0; j < stride; ++j) {
                if (bitsWrittenToByte === 8) {
                    buffer[nextBufferWriteIndex] = currentByte;
                    ++nextBufferWriteIndex;
                    currentByte = 0; // Shouldn't be actually necessary to reset
                    bitsWrittenToByte = 0;
                }

                const bitToAddToByte = (blockBuffer[i] >> (stride - j - 1)) & 1;
                currentByte = (currentByte << 1) + bitToAddToByte;
                ++bitsWrittenToByte;
            }
        }

        // Write remaining partially filled byte
        buffer[nextBufferWriteIndex] = currentByte;
        ++nextBufferWriteIndex;
        currentByte = 0; // Shouldn't be actually necessary to reset
        bitsWrittenToByte = 0;

        return buffer;
    }

    private _createBlockStatePalette(blockMapping: BlockMapping) {
        const blockStatePalette = Array(Object.keys(blockMapping).length);

        blockMapping.forEach((index, blockName) => {
            blockStatePalette[index] = { Name: { type: TagType.String, value: blockName } };
        });
        blockStatePalette[0] = { Name: { type: TagType.String, value: 'minecraft:air' } };

        return blockStatePalette;
    }

    private _convertToNBT(blockMesh: BlockMesh) {
        const bounds = blockMesh.getVoxelMesh()?.getBounds();
        const sizeVector = Vector3.sub(bounds.max, bounds.min).add(1);

        const bufferSize = sizeVector.x * sizeVector.y * sizeVector.z;
        // [2026-12-12] TotalVolume 在 litematic 规范里是 Int；2048 格高时体积可达 2.4e9，
        // 超出 i32 上限会让序列化抛 RangeError。夹到上限，仅影响统计显示，不影响方块数据。
        const totalVolume = Math.min(bufferSize, 0x7FFFFFFF);
        const blockMapping = this._createBlockMapping(blockMesh);

        const blockStates = this._createBlockStates(blockMesh, blockMapping);
        const blockStatePalette = this._createBlockStatePalette(blockMapping);
        const numBlocks = blockMesh.getBlocks().length;

        const nbt: NBT = {
            type: TagType.Compound,
            name: 'Litematic',
            value: {
                Metadata: {
                    type: TagType.Compound, value: {
                        Author: { type: TagType.String, value: '' },
                        Description: { type: TagType.String, value: '' },
                        // [2026-10-31] mmd-to-mcbuild 兼容修复：新版 Litematica / litemapy
                        // 读 Metadata.EnclosingSize；保留旧字段 Size 双写以兼容两类读取方。
                        EnclosingSize: {
                            type: TagType.Compound, value: {
                                x: { type: TagType.Int, value: sizeVector.x },
                                y: { type: TagType.Int, value: sizeVector.y },
                                z: { type: TagType.Int, value: sizeVector.z },
                            },
                        },
                        Size: {
                            type: TagType.Compound, value: {
                                x: { type: TagType.Int, value: sizeVector.x },
                                y: { type: TagType.Int, value: sizeVector.y },
                                z: { type: TagType.Int, value: sizeVector.z },
                            },
                        },
                        Name: { type: TagType.String, value: '' },
                        RegionCount: { type: TagType.Int, value: 1 },
                        TimeCreated: { type: TagType.Long, value: [0, 0] },
                        TimeModified: { type: TagType.Long, value: [0, 0] },
                        TotalBlocks: { type: TagType.Int, value: numBlocks },
                        TotalVolume: { type: TagType.Int, value: totalVolume },
                    },
                },
                Regions: {
                    type: TagType.Compound, value: {
                        Unnamed: {
                            type: TagType.Compound, value: {
                                BlockStates: { type: TagType.LongArray, value: blockStates },
                                PendingBlockTicks: { type: TagType.List, value: { type: TagType.Int, value: [] } },
                                Position: {
                                    type: TagType.Compound, value: {
                                        x: { type: TagType.Int, value: 0 },
                                        y: { type: TagType.Int, value: 0 },
                                        z: { type: TagType.Int, value: 0 },
                                    },
                                },
                                BlockStatePalette: { type: TagType.List, value: { type: TagType.Compound, value: blockStatePalette } },
                                Size: {
                                    type: TagType.Compound, value: {
                                        x: { type: TagType.Int, value: sizeVector.x },
                                        y: { type: TagType.Int, value: sizeVector.y },
                                        z: { type: TagType.Int, value: sizeVector.z },
                                    },
                                },
                                PendingFluidTicks: { type: TagType.List, value: { type: TagType.Int, value: [] } },
                                TileEntities: { type: TagType.List, value: { type: TagType.Int, value: [] } },
                                Entities: { type: TagType.List, value: { type: TagType.Int, value: [] } },
                            },
                        },
                    },
                },
                MinecraftDataVersion: { type: TagType.Int, value: AppConstants.DATA_VERSION },
                Version: { type: TagType.Int, value: 5 },
            },
        };

        return nbt;
    }
}
