import {
    Award, BadgeCheck, BookOpen, Camera, EyeOff, Gamepad2, Image, Lock, LogIn, LogOut, MessageSquare, MessageSquareX, ShieldAlert,
    ThumbsUp, Trophy, UserMinus, UserPen, UserPlus, Users
} from '@lucide/vue';
import { clock, dateTime, duration } from './format';
import { lang, t } from './i18n';

export const FILTERS = [
    { key: '', label: '全部' },
    { key: 'game,hidden', label: '游戏' },
    { key: 'online,offline', label: '上下线' },
    { key: 'achievement,badge_added,level', label: '成就徽章' },
    { key: 'friend_added,friend_removed,group_added,group_removed', label: '好友群组' },
    {
        key: 'comment_added,comment_removed,artwork_added,artwork_removed,guide_added,guide_removed,screenshot_added,screenshot_removed,review_added,review_removed',
        label: '社区内容'
    },
    { key: 'profile,privacy,bans', label: '资料' }
];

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
            return item(EyeOff, t('显示离线时玩了 {game}', { game }),
                t('推断约 {d}，大概在 {a}–{b}', { d: duration(d.end - d.start), a: clock(d.start), b: clock(d.end) }));
        case 'achievement': return item(Trophy, t('解锁成就“{name}”', { name: d.name }), [d.game, d.description].filter(Boolean).join(' · '));
        case 'level': return item(BadgeCheck, t('Steam 等级 {a} → {b}', { a: d.old, b: d.new }));
        case 'badge_added':
            return item(Award, d.appid ? t('获得 {game} 徽章（{n} 级）', { game, n: d.level }) : t(STEAM_BADGES[d.badgeid] ?? '获得 Steam 活动徽章', { n: d.level }));
        case 'friend_added': return item(UserPlus, t('和 {name} 成为好友', { name: d.friend_name }));
        case 'friend_removed': return item(UserMinus, t('与 {name} 不再是好友', { name: d.friend_name }), t('看不出是谁删除的，也可能是对方账号变化'));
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
    group_added: [Users, '加入 {n} 个群组', (d) => d.name],
    screenshot_added: [Camera, '发布 {n} 张截图', (d) => d.game ?? d.title]
};

/** 同一天里同一个人连续三条以上的同类动态合成一条，点开再看明细。 */
export function condense(events) {
    const out = [];
    for (const e of events) {
        const last = out.at(-1);
        if (last && MERGE[e.kind] && last.kind === e.kind && last.steamid === e.steamid) last.all.push(e);
        else out.push({ ...e, all: [e] });
    }
    return out.flatMap((g) => {
        if (g.all.length < 3) return g.all.map((e) => ({ ...e, view: describe(e) }));
        const [icon, text, label] = MERGE[g.kind];
        const names = [...new Set(g.all.map((e) => label(e.data)).filter(Boolean))];
        const detail = names.slice(0, 5).join(lang.value === 'zh' ? '、' : ', ') + (names.length > 5 ? '…' : '');
        return [{ ...g, view: { icon, text: t(text, { n: g.all.length }), detail }, more: g.all.map((e) => ({ id: e.id, at: e.at, view: describe(e) })) }];
    });
}
