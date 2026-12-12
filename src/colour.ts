import { AppConfig } from './config';
import { random as detRandom } from './random';
import { TBrand } from './util/type_util';

const hsv_rgb = require('hsv-rgb');

export type RGBA = {
    r: number,
    g: number,
    b: number,
    a: number
}

export type RGBA_255 = TBrand<RGBA, '255'>;

export namespace RGBAUtil {
    export function toString(a: RGBA) {
        return `(${a.r}, ${a.g}, ${a.b}, ${a.a})`;
    }

    export function randomPretty(): RGBA {
        /* [2026-12-12] 确定性随机：缺贴图材质会拿它当占位色，
           若用 Math.random 则这类模型每次转换的产物颜色都不同。 */
        const hue = detRandom() * 360;
        const sat = 65;
        const val = 85;

        const rgb: number[] = hsv_rgb(hue, sat, val);

        return {
            r: rgb[0] / 255,
            g: rgb[1] / 255,
            b: rgb[2] / 255,
            a: 1.0,
        }
    }

    export function random(): RGBA {
        /* [2026-12-12] 同上：确定性随机。注意必须用别名 detRandom，
           否则会解析到本函数自身，形成无限递归。 */
        return {
            r: detRandom(),
            g: detRandom(),
            b: detRandom(),
            a: 1.0,
        };
    }

    /* [2026-11-20] mmd-to-mcbuild：RGB→HSV（供饱和度调整用） */
    function _rgbToHsv(r: number, g: number, b: number): [number, number, number] {
        const max = Math.max(r, g, b), min = Math.min(r, g, b);
        const d = max - min;
        let h = 0;
        if (d > 0) {
            if (max === r) h = 60 * (((g - b) / d) % 6);
            else if (max === g) h = 60 * ((b - r) / d + 2);
            else h = 60 * ((r - g) / d + 4);
        }
        if (h < 0) h += 360;
        const s = max === 0 ? 0 : d / max;
        return [h, s, max];
    }

    /* [2026-11-20] mmd-to-mcbuild 方案①：饱和度提升——治理"高明度淡色塌缩成灰白"。
       factor=1 不变；灰白色（s≈0）不受影响；只动 s，不动色相与明度。 */
    export function adjustSaturation(c: RGBA, factor: number): RGBA {
        if (factor === 1.0) {
            return c;
        }
        const [h, s, v] = _rgbToHsv(c.r, c.g, c.b);
        const rgb: number[] = hsv_rgb(h, Math.min(1.0, s * factor) * 100, v * 100);
        return { r: rgb[0] / 255, g: rgb[1] / 255, b: rgb[2] / 255, a: c.a };
    }

    /* [2026-11-20] mmd-to-mcbuild 方案①补充：淡彩下限。
       乘法对 s≈0.03~0.12 的"蓝紫倾向近白"像素失效（×1.6 后仍落白块）。
       对色相在 [hueMin,hueMax]（蓝紫区）且明度足够的像素，把饱和度托底到 floor。
       中性纯白（肤色/白裙，s≈0 且不在色相窗口）不受影响。 */
    export function pastelFloor(c: RGBA, floor: number, hueMin = 190, hueMax = 290, valueMin = 0.6): RGBA {
        const [h, s, v] = _rgbToHsv(c.r, c.g, c.b);
        if (h < hueMin || h > hueMax || v < valueMin || s >= floor) {
            return c;
        }
        const rgb: number[] = hsv_rgb(h, floor * 100, v * 100);
        return { r: rgb[0] / 255, g: rgb[1] / 255, b: rgb[2] / 255, a: c.a };
    }

    export function toHexString(a: RGBA) {
        const r = Math.floor(255 * a.r).toString(16).padStart(2, '0');
        const g = Math.floor(255 * a.g).toString(16).padStart(2, '0');
        const b = Math.floor(255 * a.b).toString(16).padStart(2, '0');
        return `#${r}${g}${b}`;
    }

    export function fromHexString(str: string) {
        return {
            r: parseInt(str.substring(1, 3), 16) / 255,
            g: parseInt(str.substring(3, 5), 16) / 255,
            b: parseInt(str.substring(5, 7), 16) / 255,
            a: 1.0,
        };
    }

    export function toUint8String(a: RGBA) {
        return `(${Math.floor(255 * a.r)}, ${Math.floor(255 * a.g)}, ${Math.floor(255 * a.b)}, ${Math.floor(255 * a.a)})`;
    }

    export function toRGBA255(c: RGBA): RGBA_255 {
        const out: RGBA = {
            r: c.r * 255,
            g: c.r * 255,
            b: c.r * 255,
            a: c.r * 255,
        };
        return out as RGBA_255;
    }

    export function fromRGBA255(c: RGBA_255): RGBA {
        const out: RGBA = {
            r: c.r / 255,
            g: c.g / 255,
            b: c.b / 255,
            a: c.a / 255,
        };
        return out;
    }

    export function add(a: RGBA, b: RGBA) {
        a.r += b.r;
        a.g += b.g;
        a.b += b.b;
        a.a += b.a;
    }

    export function lerp(a: RGBA, b: RGBA, alpha: number) {
        return {
            r: a.r * (1 - alpha) + b.r * alpha,
            g: a.g * (1 - alpha) + b.g * alpha,
            b: a.b * (1 - alpha) + b.b * alpha,
            a: a.a * (1 - alpha) + b.a * alpha,
        };
    }

    /**
     * Note this is a very naive approach to averaging a colour
     */
    export function average(...colours: RGBA[]) {
        const avg = { r: 0.0, g: 0.0, b: 0.0, a: 0.0 };
        for (let i = 0; i < colours.length; ++i) {
            avg.r += colours[i].r;
            avg.g += colours[i].g;
            avg.b += colours[i].b;
            avg.a += colours[i].a;
        }
        avg.r /= colours.length;
        avg.g /= colours.length;
        avg.b /= colours.length;
        avg.a /= colours.length;
        return avg;
    }

    export function squaredDistance(a: RGBA, b: RGBA) {
        let squaredDistance = 0.0;
        squaredDistance += (a.r - b.r) * (a.r - b.r);
        squaredDistance += (a.g - b.g) * (a.g - b.g);
        squaredDistance += (a.b - b.b) * (a.b - b.b);
        squaredDistance += (a.a - b.a) * (a.a - b.a) * AppConfig.Get.ALPHA_BIAS;
        return squaredDistance;
    }

    export function copy(a: RGBA): RGBA {
        return {
            r: a.r,
            g: a.g,
            b: a.b,
            a: a.a,
        };
    }

    export function copy255(a: RGBA_255): RGBA_255 {
        return {
            r: a.r,
            g: a.g,
            b: a.b,
            a: a.a,
        } as RGBA_255;
    }

    export function toArray(a: RGBA): number[] {
        return [a.r, a.g, a.b, a.a];
    }

    export function bin(col: RGBA, resolution: TColourAccuracy) {
        const binnedColour: RGBA = {
            r: Math.floor(Math.floor(col.r * resolution) * (255 / resolution)),
            g: Math.floor(Math.floor(col.g * resolution) * (255 / resolution)),
            b: Math.floor(Math.floor(col.b * resolution) * (255 / resolution)),
            a: Math.floor(Math.ceil(col.a * resolution) * (255 / resolution)),
        };

        return binnedColour as RGBA_255;
    }

    /**
     * Encodes a colour as a single number.
     * Note this will bin colours together.
     * @param col The colour to hash.
     * @param resolution An uint8, the larger the more accurate the hash.
     */
    export function hash(col: RGBA, resolution: TColourAccuracy): number {
        const r = Math.floor(col.r * resolution);
        const g = Math.floor(col.g * resolution);
        const b = Math.floor(col.b * resolution);
        const a = Math.floor(col.a * resolution);

        let hash = r;
        hash = (hash << 8) + g;
        hash = (hash << 8) + b;
        hash = (hash << 8) + a;
        return hash;
    }

    export function hash255(col: RGBA_255) {
        let hash = col.r;
        hash = (hash << 8) + col.g;
        hash = (hash << 8) + col.b;
        hash = (hash << 8) + col.a;
        return hash;
    }

    export type TColourAccuracy = number;
}

export namespace RGBAColours {
    export const RED: RGBA = { r: 1.0, g: 0.0, b: 0.0, a: 1.0 };
    export const GREEN: RGBA = { r: 0.0, g: 1.0, b: 0.0, a: 1.0 };
    export const BLUE: RGBA = { r: 0.0, g: 0.0, b: 1.0, a: 1.0 };

    export const YELLOW: RGBA = { r: 1.0, g: 1.0, b: 0.0, a: 1.0 };
    export const CYAN: RGBA = { r: 0.0, g: 1.0, b: 1.0, a: 1.0 };
    export const MAGENTA: RGBA = { r: 1.0, g: 0.0, b: 1.0, a: 1.0 };

    export const WHITE: RGBA = { r: 1.0, g: 1.0, b: 1.0, a: 1.0 };
    export const BLACK: RGBA = { r: 0.0, g: 0.0, b: 0.0, a: 1.0 };
}
