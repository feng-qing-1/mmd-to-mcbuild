/**
 * [2026-12-12] 确定性随机源。
 *
 * 原实现各处直接调用 Math.random()，导致同一模型、同一参数每次转换会产生十几个方块的差异
 * （抖动偏移 + 体素采样点落位不同），产物无法逐字节复现：改动前后没法用指纹比对，
 * 出问题也没法重现同一个坏样本。
 *
 * 这里换成固定种子的 mulberry32，并在每次体素化开始时重置（见 IVoxeliser.voxelise）。
 * 于是"一次转换"内部的随机序列完全恒定，且不会跨次累积——同一进程连转两次结果也一致。
 *
 * 注意：种子本身参与结果。改动本行常量等同于改变所有产物的颜色细节，
 * 需要重跑一轮视觉验收，不可当作无害重构。
 */
const SEED = 0x5EED1234;

let _state = SEED >>> 0;

export function resetRandom(seed: number = SEED) {
    _state = seed >>> 0;
}

export function random(): number {
    _state = (_state + 0x6D2B79F5) >>> 0;
    let t = _state;
    t = Math.imul(t ^ (t >>> 15), t | 1) ^ t;
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
}

export const Random = {
    reset: resetRandom,
    next: random,
};
