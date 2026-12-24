import {
    Award, BadgeCheck, BookOpen, Camera, Crosshair, EyeOff, Gamepad2, Heart, HeartOff, Image, Library, Lock, LogIn, LogOut, MessageSquare, MessageSquareX, ShieldAlert,
    PackageMinus, PackagePlus, Palette, ThumbsUp, Trophy, UserMinus, UserPen, UserPlus, Users
} from '@lucide/vue';
import { clock, dateTime, duration } from './format';
import { lang, t } from './i18n';

/** 每类动态固定一种颜色和图标，筛选按钮和列表用同一套。 */
export const GROUPS = [
    { label: '游戏', icon: Gamepad2, color: 'var(--series-6)', kinds: ['game', 'hidden', 'cs2'] },
    { label: '游戏库', icon: Library, color: 'var(--series-3)', kinds: ['game_added', 'game_removed', 'wishlist_added', 'wishlist_removed'] },
    { label: '上下线', icon: LogIn, color: 'var(--series-other)', kinds: ['online', 'offline'] },
    { label: '成就徽章', icon: Trophy, color: 'var(--series-4)', kinds: ['achievement', 'badge_added', 'level'] },
    { label: '好友群组', icon: Users, color: 'var(--series-1)', kinds: ['friend_added', 'friend_removed', 'group_added', 'group_removed'] },
    {
        label: '社区内容', icon: MessageSquare, color: 'var(--series-5)',
        kinds: ['comment', 'artwork', 'guide', 'screenshot', 'review'].flatMap((k) => [`${k}_added`, `${k}_removed`])
    },
    { label: '资料', icon: UserPen, color: 'var(--series-7)', kinds: ['profile', 'look', 'privacy', 'bans'] }
];
const COLORS = Object.fromEntries(GROUPS.flatMap((g) => g.kinds.map((k) => [k, g.color])));
export const colorOf = (kind) => COLORS[kind] ?? 'var(--series-other)';

/** 主页装扮的各个位置，展示柜的种类编号来自 Steam。 */
export const LOOK = { profile_background: '主页背景', mini_profile_background: '小资料卡背景', avatar_frame: '头像框', animated_avatar: '动态头像', profile_modifier: '特殊主页' };
export const SHOWCASES = {
    1: '稀有成就', 2: '游戏收藏', 3: '物品', 4: '交易物品', 5: '徽章', 6: '最爱的游戏', 7: '截图', 8: '自定义文字', 9: '最爱的群组', 10: '评测',
    11: '创意工坊', 12: '我的创意工坊', 13: '作品', 14: '视频', 15: '最爱的指南', 16: '我的指南', 17: '成就', 22: '精选作品', 23: '全成就游戏'
};
export const itemImage = (path) => `https://shared.fastly.steamstatic.com/community_assets/images/${path}`;

export const cs2Text = (d) => [
    d.matches && t('{n} 场比赛赢 {w} 场', { n: d.matches, w: d.match_wins }), d.rounds && t('{n} 回合赢 {w} 回合', { n: d.rounds, w: d.round_wins }),
    d.headshots && t('爆头 {n}', { n: d.headshots }), d.mvps && `MVP ${d.mvps}`
].filter(Boolean).join(' · ');

function lookText(changes) {
    return changes.map(({ slot, old, new: now }) => {
        if (slot === 'showcases') return t('展示柜有变化');
        if (slot === 'theme') return t('主题 {a} → {b}', { a: old || t('空'), b: now || t('空') });
        return `${t(LOOK[slot])} ${old?.name || t('空')} → ${now?.name || t('空')}`;
    }).join('\n');
}

const FIELDS = { name: '昵称', avatar: '头像', visibility: '资料可见性', summary: '个人简介', custom_url: '自定义链接' };
const VISIBILITY = { 1: '私密', 2: '仅好友', 3: '公开' };
const STEAM_BADGES = { 1: '获得 Steam 服役 {n} 年徽章', 2: '获得 Steam 社区徽章（{n} 级）', 13: '获得游戏收藏家徽章（{n} 款游戏）' };
const shown = (field, v) => (field === 'visibility' ? t(VISIBILITY[v] ?? '未知') : v || t('空'));

/** 返回 { icon, text, detail, link }；全部作为纯文本渲染。 */
export function describe(e) {
    const d = e.data;
    const item = (icon, text, detail, link) => ({ icon, text, detail, link });
    const file = `https://steamcommunity.com/sharedfiles/filedetails/?id=${d.item}`;
    const game = d.game ?? t('某个游戏');
    switch (e.kind) {
        case 'online': return item(LogIn, t('上线'));
        case 'offline': return item(LogOut, t('下线'));
        case 'game':
            if (!d.new) return item(Gamepad2, t('退出 {game}', { game: d.old }));
            return item(Gamepad2, d.old ? t('从 {a} 换到 {b}', { a: d.old, b: d.new }) : t('开始玩 {game}', { game: d.new }));
        case 'hidden':
            return item(EyeOff, d.open ? t('可能正在隐身玩 {game}', { game }) : d.online ? t('在线但没显示游戏时玩了 {game}', { game }) : t('显示离线时玩了 {game}', { game }),
                d.unlock ? t('{time} 解锁了成就，当时在玩；时长等 Steam 更新', { time: clock(d.unlock) }) : d.open
                    ? t('约 {a} 开始，已玩至少 {d}，还没看到退出', { a: clock(d.start), d: duration(d.end - d.start) }) : d.margin == null
                    ? t('推断约 {d}，大概在 {a}–{b}', { d: duration(d.end - d.start), a: clock(d.start), b: clock(d.end) })
                    : t('推断 {d}，{a}–{b}（前后 {n} 分钟）', { d: duration(d.end - d.start), a: clock(d.start), b: clock(d.end), n: Math.max(1, Math.ceil(d.margin / 60)) }));
        case 'cs2':
            return item(Crosshair, t('CS2 新增 {k} 杀 {d} 死', { k: d.kills, d: d.deaths }),
                [cs2Text(d), d.unseen && t('没显示在玩，可能隐身')].filter(Boolean).join(' · '));
        case 'game_added': return item(PackagePlus, t('游戏库多了 {game}', { game }));
        case 'game_removed': return item(PackageMinus, t('游戏库少了 {game}', { game }), t('可能是退款、移除或设为私密'));
        case 'wishlist_added': return item(Heart, t('愿望单加入 {game}', { game }));
        case 'wishlist_removed': return item(HeartOff, t('愿望单移除 {game}', { game }));
        case 'look': return item(Palette, t('换了主页装扮'), lookText(d.changes));
        case 'achievement': return item(Trophy, t('解锁成就“{name}”', { name: d.name }), [d.game, d.description].filter(Boolean).join(' · '));
        case 'level': return item(BadgeCheck, t('Steam 等级 {a} → {b}', { a: d.old, b: d.new }));
        case 'badge_added':
            return item(Award, d.appid ? t('获得 {game} 徽章（{n} 级）', { game, n: d.level }) : t(STEAM_BADGES[d.badgeid] ?? '获得 Steam 活动徽章', { n: d.level }));
        case 'friend_added': return item(UserPlus, t('和 {name} 成为好友', { name: d.friend_name }));
        case 'friend_removed': return item(UserMinus, t('与 {name} 不再是好友', { name: d.friend_name }));
        case 'group_added': return item(Users, t('加入群组 {name}', { name: d.name ?? '' }));
        case 'group_removed': return item(Users, t('离开群组 {name}', { name: d.name ?? '' }));
        case 'comment_added': return item(MessageSquare, t('{name} 在主页留言', { name: d.author }), d.text);
        case 'comment_removed': return item(MessageSquareX, t('{name} 的留言消失了', { name: d.author }), d.text);
        case 'screenshot_added': return item(Camera, t('发布截图'), [d.game, d.title].filter(Boolean).join(' · '), file);
        case 'screenshot_removed': return item(Camera, t('截图消失了'), d.title);
        case 'artwork_added': return item(Image, t('发布作品'), d.title, file);
        case 'artwork_removed': return item(Image, t('作品消失了'), d.title);
        case 'guide_added': return item(BookOpen, t('发布指南'), d.title, file);
        case 'guide_removed': return item(BookOpen, t('指南消失了'), d.title);
        case 'review_added': return item(ThumbsUp, d.recommended ? t('推荐 {game}', { game }) : t('不推荐 {game}', { game }), d.text);
        case 'review_removed': return item(ThumbsUp, t('{game} 的评测消失了', { game }), d.text);
        case 'privacy':
            return item(Lock, { playtime: d.public ? t('公开了游戏时长') : t('不再公开游戏时长'), friends: d.public ? t('公开了好友列表') : t('不再公开好友列表') }[d.item]);
        case 'bans': return item(ShieldAlert, t('封禁记录有变化'), t('VAC 封禁 {a} → {b} 次，游戏封禁 {c} → {d} 次', {
            a: d.old.NumberOfVACBans ?? 0, b: d.new.NumberOfVACBans ?? 0, c: d.old.NumberOfGameBans ?? 0, d: d.new.NumberOfGameBans ?? 0 }));
        case 'profile':
            return item(UserPen, t('修改了{field}', { field: t(FIELDS[d.field] ?? d.field) }),
                d.field === 'avatar' ? null : `${shown(d.field, d.old)} → ${shown(d.field, d.new)}`);
        default: return item(BadgeCheck, e.kind);
    }
}

const MERGE = {
    achievement: [Trophy, '解锁 {n} 个成就', (d) => d.game],
    badge_added: [Award, '获得 {n} 个徽章', (d) => d.game ?? 'Steam'],
    friend_added: [UserPlus, '新增 {n} 位好友', (d) => d.friend_name],
    game_added: [PackagePlus, '游戏库多了 {n} 款游戏', (d) => d.game],
    wishlist_added: [Heart, '愿望单加入 {n} 款游戏', (d) => d.game],
    group_added: [Users, '加入 {n} 个群组', (d) => d.name],
    screenshot_added: [Camera, '发布 {n} 张截图', (d) => d.game ?? d.title]
};

const list = (names) => names.join(lang.value === 'zh' ? '、' : ', ');

/** 动态右侧的图：游戏图标、好友头像、截图或作品预览，去重后最多 6 个。 */
function media(events) {
    const out = new Map();
    for (const { kind, data: d } of events) {
        if (d.friend) out.set(d.friend, { type: 'person', to: `/u/${d.friend}`, person: { name: d.friend_name, avatar: d.friend_avatar } });
        else if (d.image && /^(screenshot|artwork|guide)/.test(kind)) out.set(d.image, { type: 'image', src: `${d.image}?imw=256&ima=fit` });
        else if (kind === 'look') d.changes.filter((c) => c.new?.image).forEach((c) => out.set(c.slot, { type: 'image', src: itemImage(c.new.image) }));
        else if (d.icon_appid) out.set(d.icon_appid, { type: 'game', appid: d.icon_appid, icon: d.icon, name: d.game });
    }
    return [...out.values()].slice(0, 6);
}

/** 同一天里同一个人连续三条以上的同类动态合成一条，点开再看明细。 */
export function condense(events) {
    const out = [];
    for (const e of events) {
        const last = out.at(-1);
        if (last && MERGE[e.kind] && last.kind === e.kind && last.steamid === e.steamid) last.all.push(e);
        else out.push({ ...e, all: [e] });
    }
    return out.flatMap((g) => {
        if (g.all.length < 3) return g.all.map((e) => ({ ...e, view: describe(e), media: media([e]) }));
        const [icon, text, label] = MERGE[g.kind];
        const counts = new Map();
        for (const name of g.all.map((e) => label(e.data)).filter(Boolean)) counts.set(name, (counts.get(name) ?? 0) + 1);
        const names = [...counts].map(([name, n]) => (n > 1 ? `${name} ×${n}` : name));
        const detail = list(names.slice(0, 5)) + (names.length > 5 ? '…' : '');
        return [{ ...g, view: { icon, text: t(text, { n: g.all.length }), detail }, media: media(g.all), more: g.all.map((e) => ({ id: e.id, at: e.at, view: describe(e) })) }];
    });
}
