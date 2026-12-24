import { t } from './i18n';

/** CS2 名称和段位（改写自 xyy1337/SteamRecorder，MIT）。 */
const MAPS = { de_dust2: 'Dust II', de_cbble: 'Cobblestone', de_stmarc: 'St. Marc', de_dust: 'Dust' };
export const mapName = (id) => MAPS[id] ?? String(id ?? '').replace(/^[a-z]+_/, '').replace(/^./, (c) => c.toUpperCase());

const SOURCES = {
    matchmaking: '官方匹配', matchmaking_competitive: '竞技模式', matchmaking_premier: '优先模式', matchmaking_wingman: '搭档模式',
    faceit: 'FACEIT', renown: 'Renown', perfect_world_arena: '完美平台', esea: 'ESEA'
};
const isPremier = (source, rank) => source === 'matchmaking_premier' || (source === 'matchmaking' && rank >= 1000);
export const sourceName = (source, rank) => t(isPremier(source, rank) ? '优先模式' : (SOURCES[source] ?? source ?? ''));
export const OUTCOMES = { win: '胜', loss: '负', tie: '平' };

/** 优先模式的官方分段颜色。 */
const TIERS = [
    [30000, '#4c3900', '#ffd800', '#ffd800'], [25000, '#560b0c', '#ec4a49', '#fff'], [20000, '#59005d', '#e314f1', '#fff'], [15000, '#402156', '#be6bfe', '#fff'],
    [10000, '#212a5a', '#687dea', '#fff'], [5000, '#2d4355', '#89bce7', '#fff'], [0, '#3a424b', '#b9c8d8', '#fff']
];
function premier(rank) {
    const [, bg, accent, fg] = TIERS.find(([min]) => rank >= min);
    return { text: rank.toLocaleString(), title: `${t('优先模式')} ${rank.toLocaleString()}`, style: { background: bg, color: fg, borderLeft: `4px double ${accent}` } };
}

/** 完美平台分数对应的字母和图标，规则同 Leetify。 */
const GRADES = [[1000, 'D'], [1150, 'C'], [1300, 'C+'], [1450, 'C++'], [1600, 'B'], [1750, 'B+'], [1900, 'B++'], [2050, 'A'], [2200, 'A+'], [2400, 'A++']];
function perfectWorld(score) {
    const hit = GRADES.find(([max]) => score <= max)?.[1];
    if (hit) return [hit, hit.replace(/\+/g, '1')];
    const stars = score - 2401;
    return [stars ? `S (${stars}★)` : 'S', `s_${stars >= 50 ? 'diamond' : stars >= 25 ? 'gold' : stars >= 10 ? 'silver' : 'brass'}`];
}

const ICONS = 'https://leetify.com/assets/images/rank-icons/';
/** 返回 { src, title } 或优先模式的 { text, title, style }；没有段位时是 null。 */
export function rankOf(source, rank) {
    if (!rank || rank < 0) return null;
    if (isPremier(source, rank)) return premier(rank);
    if (source === 'perfect_world_arena') {
        const [grade, file] = perfectWorld(rank);
        return { src: `${ICONS}perfect_world_arena${file}.png`, title: `${t('完美平台')} ${grade} · ${rank.toLocaleString()}` };
    }
    if (source === 'faceit') return { src: `${ICONS}faceit${rank}.svg`, title: `FACEIT ${rank}` };
    if (source === 'matchmaking_wingman') return { src: `${ICONS}matchmaking_wingman${rank}.png`, title: `${t('搭档模式')} ${rank}` };
    if (source === 'matchmaking' || source === 'matchmaking_competitive') return { src: `${ICONS}matchmaking${rank}.png`, title: `${t('竞技模式')} ${rank}` };
    return null;
}
