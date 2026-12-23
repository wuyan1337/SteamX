import { lang, t } from './i18n';

const pad = (n) => String(n).padStart(2, '0');
const locale = () => (lang.value === 'zh' ? 'zh-CN' : 'en');

export const clock = (ts) => {
    const d = new Date(ts * 1000);
    return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

export function dayStart(ts) {
    const d = new Date(ts * 1000);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() / 1000;
}

/** 日期；不是今年才带年份。 */
export function day(ts) {
    const d = new Date(ts * 1000);
    const year = d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric';
    return d.toLocaleDateString(locale(), { year, month: 'short', day: 'numeric' });
}

const daysAgo = (ts) => Math.round((dayStart(Date.now() / 1000) - dayStart(ts)) / 86400);
export function dayShort(ts) {
    return { 0: t('今天'), 1: t('昨天') }[daysAgo(ts)] ?? day(ts);
}
export function daySuffix(ts) {
    return daysAgo(ts) < 2 ? day(ts) : new Date(ts * 1000).toLocaleDateString(locale(), { weekday: 'short' });
}
export const dayLabel = (ts) => `${dayShort(ts)} ${daySuffix(ts)}`;
export const dateTime = (ts) => (ts ? `${day(ts)} ${clock(ts)}` : t('未知'));

export function duration(seconds) {
    const m = Math.round(seconds / 60);
    if (m < 1) return seconds > 0 ? t('不到 1 分钟') : t('{n} 分钟', { n: 0 });
    if (m < 60) return t('{n} 分钟', { n: m });
    const h = Math.floor(m / 60);
    return m % 60 && h < 100 ? t('{h} 小时 {m} 分', { h, m: m % 60 }) : t('{n} 小时', { n: h.toLocaleString() });
}

export function ago(ts, now = Date.now() / 1000) {
    if (!ts) return t('未知');
    const s = Math.max(0, now - ts);
    if (s < 90) return t('刚刚');
    if (s < 3600) return t('{n} 分钟前', { n: Math.round(s / 60) });
    if (s < 86400) return t('{n} 小时前', { n: Math.floor(s / 3600) });
    if (s < 86400 * 30) return t('{n} 天前', { n: Math.floor(s / 86400) });
    return dateTime(ts);
}

const STATES = { 1: '在线', 2: '忙碌', 3: '离开', 4: '打盹', 5: '想交易', 6: '想玩游戏' };

export function statusText(p, now) {
    if (p.private) return t('资料未公开');
    if (p.status === 'unknown') return t('未知');
    if (p.status === 'game') return `${p.game} · ${duration(Math.max(1, now - p.since))}`;
    if (p.status === 'online') return t(STATES[p.state] ?? '在线');
    return p.last_active ? t('离线，{time}活跃', { time: ago(p.last_active, now) }) : t('离线');
}
export const statusColor = (p) => ({ game: 'text-game', online: 'text-online' })[p.status] ?? 'text-muted-foreground';
export const TIERS = { very_likely: '很可能', likely: '可能', clue: '线索' };
