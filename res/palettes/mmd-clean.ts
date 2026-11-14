/**
 * [2026-10-31] mmd-to-mcbuild 新增：MMD 动漫模型专用纯净色板。
 * 只含纹理平坦、无噪点的纯色系方块——矿石/幽匿/苔藓等"脏"方块全部剔除，
 * 避免大面积纯色区域出现杂斑。保留金属/宝石块用于表现金色发饰等高光细节。
 * （对应开发计划中的"可编辑映射表"功能第一版，后续做成配置文件由用户自由增删）
 */
export const PALETTE_MMD_CLEAN = [
    'minecraft:air',
    // 混凝土 16 色（最平最纯）
    'minecraft:white_concrete', 'minecraft:orange_concrete', 'minecraft:magenta_concrete', 'minecraft:light_blue_concrete',
    'minecraft:yellow_concrete', 'minecraft:lime_concrete', 'minecraft:pink_concrete', 'minecraft:gray_concrete',
    'minecraft:light_gray_concrete', 'minecraft:cyan_concrete', 'minecraft:purple_concrete', 'minecraft:blue_concrete',
    'minecraft:brown_concrete', 'minecraft:green_concrete', 'minecraft:red_concrete', 'minecraft:black_concrete',
    // 混凝土粉末 16 色（色相同但略暗，扩充过渡档）
    'minecraft:white_concrete_powder', 'minecraft:orange_concrete_powder', 'minecraft:magenta_concrete_powder', 'minecraft:light_blue_concrete_powder',
    'minecraft:yellow_concrete_powder', 'minecraft:lime_concrete_powder', 'minecraft:pink_concrete_powder', 'minecraft:gray_concrete_powder',
    'minecraft:light_gray_concrete_powder', 'minecraft:cyan_concrete_powder', 'minecraft:purple_concrete_powder', 'minecraft:blue_concrete_powder',
    'minecraft:brown_concrete_powder', 'minecraft:green_concrete_powder', 'minecraft:red_concrete_powder', 'minecraft:black_concrete_powder',
    // 羊毛 16 色（哑光柔和）
    'minecraft:white_wool', 'minecraft:orange_wool', 'minecraft:magenta_wool', 'minecraft:light_blue_wool',
    'minecraft:yellow_wool', 'minecraft:lime_wool', 'minecraft:pink_wool', 'minecraft:gray_wool',
    'minecraft:light_gray_wool', 'minecraft:cyan_wool', 'minecraft:purple_wool', 'minecraft:blue_wool',
    'minecraft:brown_wool', 'minecraft:green_wool', 'minecraft:red_wool', 'minecraft:black_wool',
    // 陶瓦 16 色（低饱和，适合肤色/阴影）
    'minecraft:terracotta', 'minecraft:white_terracotta', 'minecraft:orange_terracotta', 'minecraft:magenta_terracotta', 'minecraft:light_blue_terracotta',
    'minecraft:yellow_terracotta', 'minecraft:lime_terracotta', 'minecraft:pink_terracotta', 'minecraft:gray_terracotta',
    'minecraft:light_gray_terracotta', 'minecraft:cyan_terracotta', 'minecraft:purple_terracotta', 'minecraft:blue_terracotta',
    'minecraft:brown_terracotta', 'minecraft:green_terracotta', 'minecraft:red_terracotta', 'minecraft:black_terracotta',
    // 白色系专用块（知更鸟这类白色主调模型的大头）
    'minecraft:quartz_block', 'minecraft:smooth_quartz', 'minecraft:quartz_pillar', 'minecraft:quartz_bricks',
    'minecraft:snow_block', 'minecraft:clay', 'minecraft:packed_ice', 'minecraft:bone_block',
    // 金属/宝石块（高光细节：金饰、宝石、金属扣）
    'minecraft:gold_block', 'minecraft:iron_block', 'minecraft:diamond_block', 'minecraft:emerald_block',
    'minecraft:lapis_block', 'minecraft:redstone_block', 'minecraft:copper_block', 'minecraft:exposed_copper',
    'minecraft:weathered_copper', 'minecraft:oxidized_copper', 'minecraft:netherite_block', 'minecraft:amethyst_block',
    // 深色系专用块（眼睛、深色服装部位）
    'minecraft:obsidian', 'minecraft:crying_obsidian', 'minecraft:polished_blackstone', 'minecraft:polished_deepslate',
    'minecraft:purpur_block', 'minecraft:end_stone', 'minecraft:smooth_sandstone', 'minecraft:smooth_stone',
];
