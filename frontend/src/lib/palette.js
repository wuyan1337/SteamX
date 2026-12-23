/** 颜色跟着游戏走，不随排名或时间范围变化。 */
export const gameColors = (appids) => Object.fromEntries((appids ?? []).map((id, i) => [String(id), `var(--series-${i + 1})`]));
export const OTHER = 'var(--series-other)';
