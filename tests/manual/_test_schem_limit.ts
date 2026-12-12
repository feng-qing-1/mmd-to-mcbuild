/** schem 上限边界：体积超过 2^31 时应立即给出可读错误，而不是写一半崩在 writeInt32BE */
import { SchemExporter } from './src/exporters/schem_exporter';
import { Vector3 } from './src/vector';

function bigMock(size: Vector3) {
    return {
        getVoxelMesh: () => ({
            getBounds: () => ({
                min: new Vector3(0, 0, 0),
                max: new Vector3(size.x - 1, size.y - 1, size.z - 1),
                getDimensions: () => new Vector3(size.x - 1, size.y - 1, size.z - 1),
            }),
        }),
        getBlocks: () => [{ voxel: { position: new Vector3(0, 0, 0) }, blockInfo: { name: 'minecraft:stone' } }],
        getBlockPalette: () => ['minecraft:stone'],
    } as any;
}

const schem = new SchemExporter();

// 上限已回退到 1024，2048 不再能通过 GUI/CLI 触达；
// 这里用它的包围盒当"超限体积"的合成输入，验证 schem 的 2GB 保护仍然生效。
try {
    schem.export(bigMock(new Vector3(1285, 2047, 916)));
    console.log('[FAIL] 2048 尺寸本应拒绝，实际却通过了');
} catch (e: any) {
    const msg = e?.message ?? String(e);
    console.log('[PASS] 超限体积被拒绝');
    console.log('       错误信息:', msg);
    console.log('       是否可读提示:', msg.includes('体积过大') && msg.includes('litematic'));
}

// 1024 格高（体积 3e8，仍然合法）应当能通过预检（真导出会很慢，这里只验证不抛预检错误）
try {
    const r: any = schem.export(bigMock(new Vector3(641, 1023, 458)));
    console.log('[PASS] 1024 尺寸通过（导出', r.content.length, '字节压缩数据）');
} catch (e: any) {
    console.log('[FAIL] 1024 尺寸被误拒:', e?.message);
}
