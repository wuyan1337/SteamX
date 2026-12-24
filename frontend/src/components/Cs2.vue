<script setup>
    import { computed, onMounted, ref } from 'vue';
    import { api } from '@/lib/api';
    import { cs2Text } from '@/lib/events';
    import { t } from '@/lib/i18n';
    import { dateTime } from '@/lib/format';
    import { mapName } from '@/lib/cs2';
    import { useStore } from '@/store';
    import Cs2Matches from './Cs2Matches.vue';
    import LoadState from './LoadState.vue';

    const props = defineProps({ steamid: { type: String, required: true } });
    const store = useStore();
    const data = ref(null);
    const error = ref('');
    const WEAPONS = {
        ak47: 'AK-47', m4a1: 'M4A4 / M4A1-S', awp: 'AWP', ssg08: 'SSG 08', deagle: 'Desert Eagle', glock: 'Glock-18', hkp2000: 'USP-S / P2000', p250: 'P250',
        fiveseven: 'Five-SeveN', tec9: 'Tec-9', elite: 'Dual Berettas', famas: 'FAMAS', galilar: 'Galil AR', aug: 'AUG', sg556: 'SG 553', scar20: 'SCAR-20', g3sg1: 'G3SG1',
        mac10: 'MAC-10', mp7: 'MP7', mp9: 'MP9', ump45: 'UMP-45', p90: 'P90', bizon: 'PP-Bizon', nova: 'Nova', xm1014: 'XM1014', mag7: 'MAG-7', sawedoff: 'Sawed-Off',
        m249: 'M249', negev: 'Negev', taser: 'Zeus x27'
    };
    const last = computed(() => {
        const m = data.value.last;
        return [t('{k} 杀 {d} 死', { k: m.kills, d: m.deaths }), t('{n} 回合赢 {w} 回合', { n: m.rounds, w: m.wins }), `MVP ${m.mvps}`, t('伤害 {n}', { n: m.damage.toLocaleString() })].join(' · ');
    });
    const percent = (a, b) => (b ? `${((a / b) * 100).toFixed(1)}%` : '—');
    const kd = (s) => (s.deaths ? (s.kills / s.deaths).toFixed(2) : '—');
    const totals = computed(() => {
        const s = data.value.total;
        return [
            [t('击杀'), s.kills.toLocaleString()], [t('击杀/死亡'), kd(s)], [t('爆头率'), percent(s.headshots, s.kills)],
            [t('比赛'), s.matches.toLocaleString()], [t('胜率'), percent(s.match_wins, s.matches)], ['MVP', s.mvps.toLocaleString()]
        ];
    });

    async function load() {
        error.value = '';
        try {
            data.value = await api(`/profiles/${props.steamid}/cs2`);
        } catch (err) {
            error.value = err.message;
        }
    }
    onMounted(load);
</script>

<template>
    <Cs2Matches v-if="store.status?.leetify_key" :steamid="steamid" />
    <p v-else-if="store.status" class="mt-4"><RouterLink to="/settings" class="underline underline-offset-2">{{ t('填 Leetify Key 可以看每场比赛和队友') }}</RouterLink></p>
    <LoadState v-if="!data" :error="error" @retry="load" />
    <p v-else-if="!data.total" class="text-muted-foreground py-6">{{ t('没有读到 CS2 战绩。') }}</p>
    <template v-else>
        <h2 v-if="store.status?.leetify_key" class="mt-10 font-semibold">{{ t('Steam 累计战绩') }}</h2>
        <dl class="my-4 grid grid-cols-3 gap-x-4 gap-y-3 border-b pb-4 sm:grid-cols-6">
            <div v-for="[label, value] in totals" :key="label"><dt class="text-muted-foreground">{{ label }}</dt><dd class="text-xl font-semibold tabular-nums">{{ value }}</dd></div>
        </dl>
        <p v-if="data.last" class="mb-6"><span class="mr-3 font-semibold">{{ t('最近一场') }}</span>{{ last }}</p>
        <h2 v-if="data.recent.length" class="mb-1 font-semibold">{{ t('最近新增') }}</h2>
        <table v-if="data.recent.length" class="mb-6 w-full tabular-nums">
            <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium">{{ t('时间') }}</th><th class="text-right font-medium">{{ t('比赛') }}</th><th class="text-right font-medium">{{ t('击杀') }}</th><th class="text-right font-medium">{{ t('死亡') }}</th><th class="hidden text-right font-medium sm:table-cell">{{ t('爆头率') }}</th><th class="text-right font-medium">MVP</th></tr></thead>
            <tbody>
                <tr v-for="r in data.recent" :key="r.id" class="border-b last:border-b-0">
                    <td class="py-2 pr-2">{{ dateTime(r.at) }}<span v-if="r.unseen" class="text-muted-foreground block">{{ t('没显示在玩，可能隐身') }}</span></td>
                    <td class="text-right" :title="cs2Text(r)">{{ r.matches ? t('{w} 胜 / {n}', { w: r.match_wins, n: r.matches }) : '—' }}</td>
                    <td class="text-right">{{ r.kills }}</td><td class="text-right">{{ r.deaths }}</td>
                    <td class="hidden text-right sm:table-cell">{{ percent(r.headshots, r.kills) }}</td><td class="text-right">{{ r.mvps }}</td>
                </tr>
            </tbody>
        </table>
        <div class="grid gap-x-10 gap-y-6 sm:grid-cols-2">
            <section v-if="data.weapons.length">
                <h2 class="mb-1 font-semibold">{{ t('常用武器') }}</h2>
                <table class="w-full tabular-nums">
                    <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium">{{ t('武器') }}</th><th class="text-right font-medium">{{ t('击杀') }}</th><th class="text-right font-medium">{{ t('命中率') }}</th></tr></thead>
                    <tbody><tr v-for="w in data.weapons" :key="w.id" class="border-b last:border-b-0"><td class="py-2">{{ WEAPONS[w.id] ?? w.id }}</td><td class="text-right">{{ w.kills.toLocaleString() }}</td><td class="text-right">{{ percent(w.hits, w.shots) }}</td></tr></tbody>
                </table>
            </section>
            <section v-if="data.maps.length">
                <h2 class="mb-1 font-semibold">{{ t('常玩地图') }}</h2>
                <table class="w-full tabular-nums">
                    <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium">{{ t('地图') }}</th><th class="text-right font-medium">{{ t('回合') }}</th><th class="text-right font-medium">{{ t('回合胜率') }}</th></tr></thead>
                    <tbody><tr v-for="m in data.maps" :key="m.id" class="border-b last:border-b-0"><td class="py-2">{{ mapName(m.id) }}</td><td class="text-right">{{ m.rounds.toLocaleString() }}</td><td class="text-right">{{ percent(m.wins, m.rounds) }}</td></tr></tbody>
                </table>
            </section>
        </div>
    </template>
</template>
