<script setup>
    import { ExternalLink } from '@lucide/vue';
    import { computed, onMounted, ref } from 'vue';
    import { Button } from '@/components/ui/button';
    import { api } from '@/lib/api';
    import { mapName, OUTCOMES, rankOf, sourceName } from '@/lib/cs2';
    import { clock, day } from '@/lib/format';
    import { t } from '@/lib/i18n';
    import Cs2Rank from './Cs2Rank.vue';
    import LeetifyBadge from './LeetifyBadge.vue';
    import LoadState from './LoadState.vue';

    const props = defineProps({ steamid: { type: String, required: true } });
    const PAGE = 20;
    const data = ref(null);
    const error = ref('');
    const shown = ref(PAGE);
    const COLORS = { win: 'text-online', loss: 'text-destructive', tie: 'text-muted-foreground' };
    const fixed = (v, n) => (v == null ? '—' : Number(v).toFixed(n));
    const percent = (v) => (v == null ? '—' : `${v.toFixed(1)}%`);
    const signed = (v) => (v == null ? '—' : `${v >= 0 ? '+' : ''}${(v * 100).toFixed(2)}`); // 和 Leetify 网页的写法一样

    const summary = computed(() => {
        const p = data.value.profile;
        return [
            [t('比赛'), p.total_matches?.toLocaleString() ?? '—'], [t('胜率'), p.winrate == null ? '—' : percent(p.winrate * 100)], [t('头部命中率'), percent(p.stats?.accuracy_head)],
            [t('反应时间'), p.stats?.reaction_time_ms == null ? '—' : `${Math.round(p.stats.reaction_time_ms)} ms`], [t('预瞄'), p.stats?.preaim == null ? '—' : `${fixed(p.stats.preaim, 2)}°`],
            [t('瞄准'), fixed(p.rating?.aim, 0)], [t('道具'), fixed(p.rating?.utility, 0)]
        ];
    });
    const ranks = computed(() => {
        const r = data.value.profile?.ranks ?? {};
        return [
            [t('优先模式'), rankOf('matchmaking_premier', r.premier)], [t('完美平台'), rankOf('perfect_world_arena', r.perfect_world)],
            [r.faceit_elo ? `FACEIT · ${r.faceit_elo.toLocaleString()} ELO` : 'FACEIT', rankOf('faceit', r.faceit)], [t('搭档模式'), rankOf('matchmaking_wingman', r.wingman)]
        ].filter(([, rank]) => rank);
    });
    const rows = computed(() => data.value.matches.slice(0, shown.value).map((m) => ({ ...m, rankInfo: rankOf(m.source, m.rank) })));

    async function load() {
        error.value = '';
        try {
            data.value = await api(`/profiles/${props.steamid}/cs2/matches`);
        } catch (err) {
            error.value = err.message;
        }
    }
    onMounted(load);
</script>

<template>
    <LoadState v-if="!data" :error="error" @retry="load" />
    <p v-else-if="!data.profile && !data.matches.length" class="text-muted-foreground py-6">{{ t('Leetify 上没有这个玩家的数据。') }}</p>
    <section v-else class="my-4">
        <dl v-if="data.profile" class="grid grid-cols-3 gap-x-4 gap-y-3 sm:grid-cols-4 xl:grid-cols-7">
            <div v-for="[label, value] in summary" :key="label"><dt class="text-muted-foreground">{{ label }}</dt><dd class="text-xl font-semibold tabular-nums">{{ value }}</dd></div>
        </dl>
        <ul v-if="ranks.length" class="mt-4 flex flex-wrap gap-x-6 gap-y-3"><li v-for="[label, rank] in ranks" :key="label" class="flex items-center gap-2"><Cs2Rank :rank="rank" />{{ label }}</li></ul>
        <div class="mt-5 mb-1 flex flex-wrap items-center justify-between gap-3 border-t pt-4"><h2 class="font-semibold">{{ t('比赛记录') }}</h2><LeetifyBadge :steamid="steamid" /></div>
        <p v-if="!data.matches.length" class="text-muted-foreground py-4">{{ t('没有读到比赛记录。') }}</p>
        <table v-else class="w-full tabular-nums">
            <thead class="text-muted-foreground text-left">
                <tr class="border-b">
                    <th class="py-2 font-medium">{{ t('时间') }}</th><th class="font-medium">{{ t('地图') }}</th><th class="font-medium">{{ t('比分') }}</th>
                    <th class="hidden text-center font-medium sm:table-cell">{{ t('段位') }}</th><th class="text-right font-medium">K/D/A</th>
                    <th class="hidden text-right font-medium sm:table-cell">ADR</th><th class="hidden text-right font-medium sm:table-cell">{{ t('爆头') }}</th>
                    <th class="hidden text-right font-medium sm:table-cell">{{ t('评分') }}</th><th class="w-8"><span class="sr-only">Leetify</span></th>
                </tr>
            </thead>
            <tbody>
                <tr v-for="m in rows" :key="m.id" class="border-b last:border-b-0">
                    <td class="py-2 pr-2 whitespace-nowrap">{{ day(m.at) }}<span class="text-muted-foreground block text-[13px]">{{ clock(m.at) }}</span></td>
                    <td class="pr-2">{{ mapName(m.map) }}<span class="text-muted-foreground block text-[13px]">{{ sourceName(m.source, m.rank) }}</span></td>
                    <td class="pr-2 whitespace-nowrap">{{ m.own }} : {{ m.other }}<span :class="['ml-2 font-semibold', COLORS[m.outcome]]">{{ t(OUTCOMES[m.outcome]) }}</span></td>
                    <td class="hidden pr-2 text-center sm:table-cell"><Cs2Rank v-if="m.rankInfo" :rank="m.rankInfo" /><span v-else class="text-muted-foreground">—</span></td>
                    <td class="text-right whitespace-nowrap">{{ m.kills ?? '—' }}/{{ m.deaths ?? '—' }}/{{ m.assists ?? '—' }}</td>
                    <td class="hidden text-right sm:table-cell">{{ fixed(m.adr, 1) }}</td><td class="hidden text-right sm:table-cell">{{ m.headshots ?? '—' }}</td>
                    <td class="hidden text-right sm:table-cell">{{ signed(m.rating) }}</td>
                    <td class="text-right"><a :href="`https://leetify.com/app/match-details/${m.id}`" target="_blank" rel="noreferrer" :title="t('在 Leetify 查看这场比赛')" :aria-label="t('在 Leetify 查看这场比赛')" class="text-muted-foreground hover:text-foreground inline-flex p-1"><ExternalLink class="size-4" aria-hidden="true" /></a></td>
                </tr>
            </tbody>
        </table>
        <Button v-if="data.matches.length > shown" variant="outline" size="sm" class="mt-3" @click="shown += PAGE">{{ t('再显示 {n} 场', { n: Math.min(PAGE, data.matches.length - shown) }) }}</Button>
    </section>
</template>
