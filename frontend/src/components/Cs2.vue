<script setup>
    import { computed, onMounted, ref } from 'vue';
    import { api } from '@/lib/api';
    import { cs2Text } from '@/lib/events';
    import { t } from '@/lib/i18n';
    import { dateTime } from '@/lib/format';
    import LoadState from './LoadState.vue';

    const props = defineProps({ steamid: { type: String, required: true } });
    const data = ref(null);
    const error = ref('');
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
    <LoadState v-if="!data" :error="error" @retry="load" />
    <p v-else-if="!data.total" class="text-muted-foreground py-6">{{ t('没有读到 CS2 战绩。') }}</p>
    <template v-else>
        <dl class="my-4 grid grid-cols-3 gap-x-4 gap-y-3 border-b pb-4 sm:grid-cols-6">
            <div v-for="[label, value] in totals" :key="label"><dt class="text-muted-foreground">{{ label }}</dt><dd class="text-xl font-semibold tabular-nums">{{ value }}</dd></div>
        </dl>
        <h2 class="mb-1 font-semibold">{{ t('最近新增') }}</h2>
        <p v-if="!data.recent.length" class="text-muted-foreground py-3">{{ t('还没有新的战绩。') }}</p>
        <table v-else class="w-full tabular-nums">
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
    </template>
</template>
