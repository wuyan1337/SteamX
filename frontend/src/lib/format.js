const pad = (n) => String(n).padStart(2, '0');
const WEEK = '日一二三四五六';

export const clock = (ts) => {
    const d = new Date(ts * 1000);
    return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

export function dayStart(ts) {
    const d = new Date(ts * 1000);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() / 1000;
}

export function dayLabel(ts) {
    const diff = Math.round((dayStart(Date.now() / 1000) - dayStart(ts)) / 86400);
    const d = new Date(ts * 1000);
    const date = `${d.getMonth() + 1}月${d.getDate()}日`;
    if (diff === 0) return `今天 ${date}`;
    if (diff === 1) return `昨天 ${date}`;
    return `${date} 周${WEEK[d.getDay()]}`;
}

export function dateTime(ts) {
    if (!ts) return '未知';
    const d = new Date(ts * 1000);
    const year = d.getFullYear() === new Date().getFullYear() ? '' : `${d.getFullYear()}年`;
    return `${year}${d.getMonth() + 1}月${d.getDate()}日 ${clock(ts)}`;
}

export function duration(seconds) {
    const m = Math.round(seconds / 60);
    if (m < 1) return '不到 1 分钟';
    if (m < 60) return `${m} 分钟`;
    const h = Math.floor(m / 60);
    return m % 60 && h < 100 ? `${h.toLocaleString()} 小时 ${m % 60} 分` : `${h.toLocaleString()} 小时`;
}

export function ago(ts, now = Date.now() / 1000) {
    if (!ts) return '未知';
    const s = Math.max(0, now - ts);
    if (s < 90) return '刚刚';
    if (s < 3600) return `${Math.round(s / 60)} 分钟前`;
    if (s < 86400) return `${Math.floor(s / 3600)} 小时前`;
    if (s < 86400 * 30) return `${Math.floor(s / 86400)} 天前`;
    return dateTime(ts);
}

export const STATES = { 1: '在线', 2: '忙碌', 3: '离开', 4: '打盹', 5: '想交易', 6: '想玩游戏' };

export function statusText(p, now) {
    if (p.private) return '资料未公开';
    if (p.status === 'unknown') return '未知';
    if (p.status === 'game') return `${p.game} · ${duration(Math.max(0, now - p.since))}`;
    if (p.status === 'online') return STATES[p.state] ?? '在线';
    return p.last_active ? `离线 · ${ago(p.last_active, now)}活跃` : '离线';
}
export const statusColor = (p) => ({ game: 'text-game', online: 'text-online' })[p.status] ?? 'text-muted-foreground';
export const TIERS = { very_likely: '很可能', likely: '可能', clue: '线索' };
