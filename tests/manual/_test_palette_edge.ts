/** 调色板边界：palette 极小时 stride 必须 >= 2（Litematica 要求），否则文件读不了 */
import { Litematic } from './src/exporters/litematic_exporter';
import { Vector3 } from './src/vector';

function mock(palette: string[]) {
    const size = new Vector3(9, 11, 7);
    const blocks: any[] = [];
    for (let x = 0; x < size.x; x++) {
        for (let z = 0; z < size.z; z++) {
            blocks.push({ voxel: { position: new Vector3(x, (x + z) % size.y, z) }, blockInfo: { name: palette[(x * z) % palette.length] } });
        }
    }
    return {
        getVoxelMesh: () => ({ getBounds: () => ({ min: new Vector3(0, 0, 0), max: new Vector3(size.x - 1, size.y - 1, size.z - 1), getDimensions: () => new Vector3(size.x - 1, size.y - 1, size.z - 1) }) }),
        getBlocks: () => blocks,
        getBlockPalette: () => palette,
    } as any;
}

const lite = new Litematic();
const fs = require('fs');

// palette 2 种 -> blockMapping.size = 3 -> 旧算法 stride=1，新算法 stride=2
const a = lite.export(mock(['minecraft:stone', 'minecraft:glass'])) as any;
fs.writeFileSync(process.env.TEMP + '/edge_palette2.litematic', a.content);
console.log('palette=2 导出', a.content.length, '字节');

// palette 3 种 -> size 4 -> 两种算法都是 2
const b = lite.export(mock(['minecraft:stone', 'minecraft:glass', 'minecraft:oak_planks'])) as any;
fs.writeFileSync(process.env.TEMP + '/edge_palette3.litematic', b.content);
console.log('palette=3 导出', b.content.length, '字节');
