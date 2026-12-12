import { RGBA, RGBAColours, RGBAUtil } from '../colour';
import { resetRandom } from '../random';

/* [2026-11-20] mmd-to-mcbuild：材质级淡彩托底。
   OTS_MAT_FLOOR=托底饱和度（0 关闭），OTS_MAT_FLOOR_MATCH=材质名子串（逗号分隔，如 "发"）。
   只对匹配材质生效——治"全局托底会把白裙也染蓝"（2026-11-20 用户验收结论）。 */
const MAT_FLOOR = (() => {
    const raw = process.env.OTS_MAT_FLOOR;
    if (raw && /^\d+(\.\d+)?$/.test(raw)) {
        const f = parseFloat(raw);
        if (f > 0.0 && f <= 0.6) {
            // [R10 坑] 模块级代码不能调 LOGF（循环依赖期 undefined），用 console
            console.log(`[OTS_MAT_FLOOR] material-scoped saturation floor = ${f}`);
            return f;
        }
    }
    return 0.0;
})();

const MAT_FLOOR_MATCH: string[] = (() => {
    const raw = process.env.OTS_MAT_FLOOR_MATCH;
    if (raw) {
        const list = raw.split(',').map(s => s.trim()).filter(s => s.length > 0);
        if (list.length > 0) {
            console.log(`[OTS_MAT_FLOOR_MATCH] materials: ${list.join(', ')}`);
            return list;
        }
    }
    return [];
})();import { AppConfig } from '../config';
import { LOC } from '../localiser';
import { MaterialType, Mesh } from '../mesh';
import { StatusHandler } from '../status';
import { Triangle, UVTriangle } from '../triangle';
import { UV } from '../util';
import { ASSERT } from '../util/error_util';
import { Vector3 } from '../vector';
import { VoxelMesh } from '../voxel_mesh';
import { VoxeliseParams } from '../worker_types';

export abstract class IVoxeliser {
    public voxelise(mesh: Mesh, voxeliseParams: VoxeliseParams.Input): VoxelMesh {
        /* [2026-12-12] 每次体素化前重置确定性随机源：一次转换内随机序列恒定，
           且同一进程连转两次不会累积状态（否则第二次结果与第一次不同）。 */
        resetRandom();
        const voxelMesh = this._voxelise(mesh, voxeliseParams);

        StatusHandler.info(LOC('voxelise.voxel_count', { count: voxelMesh.getVoxelCount() }));

        const dim = voxelMesh.getBounds().getDimensions().add(1);
        StatusHandler.info(LOC('voxelise.voxel_mesh_dimensions', { x: dim.x, y: dim.y, z: dim.z }));

        return voxelMesh;
    }

    protected abstract _voxelise(mesh: Mesh, voxeliseParams: VoxeliseParams.Input): VoxelMesh;

    /**
     * `Location` should be in block-space.
     */
    protected _getVoxelColour(mesh: Mesh, triangle: UVTriangle, materialName: string, location: Vector3, multisample: boolean): RGBA {
        const material = mesh.getMaterialByName(materialName);
        ASSERT(material !== undefined);

        if (material.type === MaterialType.solid) {
            return RGBAUtil.copy(material.colour);
        }

        const samples: RGBA[] = [];
        for (let i = 0; i < (multisample ? AppConfig.Get.MULTISAMPLE_COUNT : 1); ++i) {
            const offset = Vector3.random().sub(0.5);
            samples.push(this._internalGetVoxelColour(
                mesh,
                triangle,
                materialName,
                offset.add(location),
            ));
        }

        const averaged = RGBAUtil.average(...samples);

        /* [2026-12-12] mmd-to-mcbuild 最终防线：纹理采样在极端情况下仍可能产出非有限值
           （贴图 alpha=0 区域、异常 UV 等）。非有限颜色会让配块阶段全部候选误差变成 NaN，
           触发 "at least one possible block" 断言。这里兜底成中灰，保证转换不中断。 */
        if (!Number.isFinite(averaged.r) || !Number.isFinite(averaged.g) || !Number.isFinite(averaged.b)) {
            return { r: 0.5, g: 0.5, b: 0.5, a: 1.0 };
        }

        /* [2026-11-20] mmd-to-mcbuild：材质级淡彩托底（取色漏斗处 materialName 可用，
           Voxel 结构不带材质所以不能放到 block_mesh 阶段） */
        if (MAT_FLOOR > 0.0 && MAT_FLOOR_MATCH.some(m => materialName.includes(m))) {
            return RGBAUtil.pastelFloor(averaged, MAT_FLOOR);
        }
        return averaged;
    }

    private _internalGetVoxelColour(mesh: Mesh, triangle: UVTriangle, materialName: string, location: Vector3) {
        const material = mesh.getMaterialByName(materialName);
        ASSERT(material !== undefined && material.type === MaterialType.textured);

        const area01 = new Triangle(triangle.v0, triangle.v1, location).getArea();
        const area12 = new Triangle(triangle.v1, triangle.v2, location).getArea();
        const area20 = new Triangle(triangle.v2, triangle.v0, location).getArea();
        const total = area01 + area12 + area20;

        const w0 = area12 / total;
        const w1 = area20 / total;
        const w2 = area01 / total;

        const uv = new UV(
            triangle.uv0.u * w0 + triangle.uv1.u * w1 + triangle.uv2.u * w2,
            triangle.uv0.v * w0 + triangle.uv1.v * w1 + triangle.uv2.v * w2,
        );

        if (isNaN(uv.u) || isNaN(uv.v)) {
            /* [2026-12-12] mmd-to-mcbuild 修复：原代码此处缺 return，算出的洋红被丢弃，
               仍然拿 NaN 的 uv 去采样 → 返回 NaN 颜色 → 配块阶段所有候选误差都是 NaN →
               "Unreachable, always at least one possible block" 断言崩溃。
               触发条件是随机采样点落在退化三角形上（total=0 → 重心权重 0/0）。
               这里改为回退到三角形重心 uv——退化时重心仍是有意义的纹理坐标。 */
            const centroidU = (triangle.uv0.u + triangle.uv1.u + triangle.uv2.u) / 3;
            const centroidV = (triangle.uv0.v + triangle.uv1.v + triangle.uv2.v) / 3;
            if (!isNaN(centroidU) && !isNaN(centroidV)) {
                return mesh.sampleTextureMaterial(materialName, new UV(centroidU, centroidV));
            }
            return RGBAUtil.copy(RGBAColours.MAGENTA);
        }

        return mesh.sampleTextureMaterial(materialName, uv);
    }
}
