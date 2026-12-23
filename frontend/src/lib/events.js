import {
    Award, BadgeCheck, Camera, EyeOff, Gamepad2, Lock, LogIn, LogOut, MessageSquare, MessageSquareX, ShieldAlert,
    ThumbsUp, Trophy, UserMinus, UserPen, UserPlus, Users
} from '@lucide/vue';
import { clock, dateTime, duration } from './format';

export const FILTERS = [
    { key: '', label: '全部' },
    { key: 'game,hidden', label: '游戏' },
    { key: 'online,offline', label: '上下线' },
    { key: 'achievement,badge_added,level', label: '成就徽章' },
    { key: 'friend_added,friend_removed,group_added,group_removed', label: '好友群组' },
    {
        key: 'comment_added,comment_removed,screenshot_added,screenshot_removed,review_added,review_removed',
        label: '评论截图'
    },
    { key: 'profile,privacy,bans', label: '资料' }
];

const FIELDS = { name: '昵称', avatar: '头像', visibility: '资料可见性', summary: '个人简介', custom_url: '自定义链接' };
const VISIBILITY = { 1: '私密', 2: '仅好友', 3: '公开' };
const shown = (field, v) => (field === 'visibility' ? (VISIBILITY[v] ?? v) : v || '空');

/** 返回 { icon, text, detail, link }；全部作为纯文本渲染。 */
export function describe(e) {
    const d = e.data;
    const item = (icon, what, detail, link) => ({ icon, text: what, detail, link });
    switch (e.kind) {
        case 'online': return item(LogIn, '上线');
        case 'offline': return item(LogOut, '下线');
        case 'game':
            if (!d.new) return item(Gamepad2, `退出 ${d.old}`);
            return item(Gamepad2, d.old ? `从 ${d.old} 换到 ${d.new}` : `开始玩 ${d.new}`);
        case 'hidden':
            return item(EyeOff, `显示离线时玩了 ${d.game ?? '某个游戏'}`,
                `推断约 ${duration(d.end - d.start)}，大概在 ${clock(d.start)}–${clock(d.end)}${d.strong ? '，有两种依据' : ''}`);
        case 'achievement':
            return item(Trophy, `解锁成就“${d.name}”`, [d.game, d.description, d.unlocked_at && dateTime(d.unlocked_at)].filter(Boolean).join(' · '));
        case 'level': return item(BadgeCheck, `Steam 等级 ${d.old} → ${d.new}`);
        case 'badge_added': return item(Award, d.appid ? `获得 ${d.game ?? '游戏'} 徽章（${d.level} 级）` : `获得 Steam 徽章（${d.level} 级）`);
        case 'friend_added': return item(UserPlus, `新增好友 ${d.friend_name}`);
        case 'friend_removed': return item(UserMinus, `与 ${d.friend_name} 不再是好友`, '看不出是谁删除的，也可能是对方账号变化');
        case 'group_added': return item(Users, `加入群组 ${d.name ?? '（名称待获取）'}`);
        case 'group_removed': return item(Users, `离开群组 ${d.name ?? '（未知）'}`);
        case 'comment_added': return item(MessageSquare, `${d.author} 在主页留言`, d.text);
        case 'comment_removed': return item(MessageSquareX, `${d.author} 的留言消失了`, d.text);
        case 'screenshot_added':
            return item(Camera, '发布截图', d.title, `https://steamcommunity.com/sharedfiles/filedetails/?id=${d.item}`);
        case 'screenshot_removed': return item(Camera, '截图消失了', d.title);
        case 'review_added': return item(ThumbsUp, `${d.recommended ? '推荐' : '不推荐'} ${d.game ?? '一款游戏'}`, d.text);
        case 'review_removed': return item(ThumbsUp, `删除了 ${d.game ?? '一款游戏'} 的评测`, d.text);
        case 'privacy':
            return item(Lock, `${{ playtime: '游戏时长', friends: '好友列表' }[d.item]}${d.public ? '变为公开' : '变为不公开'}`);
        case 'bans': return item(ShieldAlert, '封禁记录有变化',
            `VAC ${d.old.NumberOfVACBans ?? 0} → ${d.new.NumberOfVACBans ?? 0}，游戏封禁 ${d.old.NumberOfGameBans ?? 0} → ${d.new.NumberOfGameBans ?? 0}`);
        case 'profile':
            return item(UserPen, `修改了${FIELDS[d.field] ?? d.field}`,
                d.field === 'avatar' ? null : `${shown(d.field, d.old)} → ${shown(d.field, d.new)}`);
        default: return item(BadgeCheck, e.kind);
    }
}
