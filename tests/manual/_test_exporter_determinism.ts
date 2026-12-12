/**
 * 导出器确定性验证：用固定的假 BlockMesh 连续导出两次，
 * 输出必须逐字节一致（排除体素化的随机采样后，导出器本身应当是确定性的）。
 */
import { Litematic } from './src/exporters/litematic_exporter';
import { SchemExporter } from './src/exporters/schem_exporter';
import { Vector3 } from './src/vector';

function makeMockMesh(size: Vector3, palette: string[], blockPositions: Array<[number, number, number]>) {
    const blocks = blockPositions.map(([x, y, z], i) => ({
        voxel: { position: new Vector3(x, y, z) },
        blockInfo: { name: palette[i % palette.length] },
    }));

    return {
        getVoxelMesh: () => ({
            getBounds: () => ({
                min: new Vector3(0, 0, 0),
                max: new Vector3(size.x - 1, size.y - 1, size.z - 1),
                getDimensions: () => new Vector3(size.x - 1, size.y - 1, size.z - 1),
            }),
        }),
        getBlocks: () => blocks,
        getBlockPalette: () => palette,
    } as any;
}

const palette = ['minecraft:stone', 'minecraft:oak_planks', 'minecraft:glass', 'minecraft:blue_ice'];
const size = new Vector3(37, 53, 29);

// 造一批散布的方块（覆盖边界与内部）
const positions: Array<[number, number, number]> = [];
for (let x = 0; x < size.x; x += 3) {
    for (let y = 0; y < size.y; y += 5) {
        for (let z = 0; z < size.z; z += 4) {
            positions.push([x, y, z]);
        }
    }
}
positions.push([size.x - 1, size.y - 1, size.z - 1], [0, 0, 0], [size.x - 1, 0, size.z - 1]);

const mesh = makeMockMesh(size, palette, positions);

const lite = new Litematic();
const a = lite.export(mesh) as any;
const b = lite.export(mesh) as any;

const crypto = require('crypto');
const md5 = (buf: Buffer) => crypto.createHash('md5').update(buf).digest('hex');

console.log('litematic 首次:', a.content.length, '字节 md5', md5(a.content));
console.log('litematic 二次:', b.content.length, '字节 md5', md5(b.content));
console.log('litematic 确定性:', a.content.equals(b.content));

const schem = new SchemExporter();
const c = schem.export(mesh) as any;
const d = schem.export(mesh) as any;
console.log('schem 首次:', c.content.length, '字节 md5', md5(c.content));
console.log('schem 二次:', d.content.length, '字节 md5', md5(d.content));
console.log('schem 确定性:', c.content.equals(d.content));

// 结果写入临时文件，便于外部用 NBT 解析器复核
require('fs').writeFileSync(process.env.TEMP + '/mock_lite.litematic', a.content);
require('fs').writeFileSync(process.env.TEMP + '/mock_lite2.litematic', b.content);
require('fs').writeFileSync(process.env.TEMP + '/mock.schem', c.content);
console.log('方块数:', positions.length, ' 调色板:', palette.length);
