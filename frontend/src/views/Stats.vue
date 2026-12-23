<script setup>
    import { computed, ref, watch } from 'vue';
    import DailyChart from '@/components/DailyChart.vue';
    import GameIcon from '@/components/GameIcon.vue';
    import Person from '@/components/Person.vue';
    import { Button } from '@/components/ui/button';
    import { Skeleton } from '@/components/ui/skeleton';
    import { api } from '@/lib/api';
    import { duration } from '@/lib/format';
    import { t } from '@/lib/i18n';
    import { gameColors } from '@/lib/palette';
    import { useStore } from '@/store';

    const store = useStore();
    const days = ref(7);
    const data = ref(null);
    const library = ref([]);
    const colors = ref({});
    const error = ref('');
    const loading = ref(false);
    const all = ref(false);
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;

    const total = computed(() => data.value.games.reduce((n, g) => n + g.seconds, 0));
    const tracked = computed(() => data.value.days.filter((d) => d.tracked).length);
    const played = computed(() => data.value.days.filter((d) => Object.values(d.games).some((s) => s >= 60)).length);
    const active = computed(() => data.value.ranking.filter((p) => p.minutes));
    const longest = computed(() => active.value[0]?.minutes ?? 1);

    async function load() {
        const id = store.target.steamid;
        const range = days.value;
        loading.value = true;
        try {
            const [stats, profile, games] = await Promise.all([api(`/profiles/${id}/stats?days=${range}&tz=${encodeURIComponent(tz)}`), api(`/profiles/${id}`), api(`/profiles/${id}/games`)]);
            if (range !== days.value) return;
            data.value = stats;
            library.value = games.filter((g) => g.minutes).sort((a, b) => b.minutes - a.minutes).slice(0, 10);
            colors.value = gameColors(profile.palette);
            error.value = '';
        } catch (err) {
            error.value = err.message;
        } finally {
            loading.value = false;
        }
    }
    watch(days, load, { immediate: true });
</script>

<template>
    <div class="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h1 class="text-xl font-semibold">{{ t('统计') }}</h1>
        <div class="flex gap-2" role="group" :aria-label="t('时间范围')">
            <Button v-for="d in [7, 30, 90]" :key="d" size="sm" :variant="days === d ? 'default' : 'outline'" :aria-pressed="days === d" @click="days = d">{{ t('{n} 天', { n: d }) }}</Button>
        </div>
    </div>
    <p v-if="error" role="alert" class="text-destructive">{{ error }}</p>
    <Skeleton v-if="!data && !error" class="h-60 w-full" />
    <div v-if="data" :class="['space-y-10 transition-opacity', loading ? 'opacity-50' : '']">
        <p v-if="!total">{{ t('这段时间没有记录到游玩。') }}</p>
        <section v-else>
            <p class="mb-4">
                <span class="text-2xl font-semibold">{{ duration(total) }}</span>
                <span class="text-muted-foreground ml-3">{{ t('记录了 {n} 天，其中 {m} 天有玩', { n: tracked, m: played }) }}</span>
            </p>
            <DailyChart :days="data.days" :games="data.games" :colors="colors" />
        </section>
        <section v-if="data.games.length">
            <h2 class="mb-2 text-base font-semibold">{{ t('玩得最多的游戏') }}</h2>
            <table class="w-full">
                <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium" colspan="2">{{ t('游戏') }}</th><th class="text-right font-medium whitespace-nowrap">{{ t('玩过几天') }}</th><th class="hidden text-right font-medium sm:table-cell">{{ t('其中隐身') }}</th><th class="text-right font-medium">{{ t('时长') }}</th></tr></thead>
                <tbody>
                    <tr v-for="g in data.games" :key="g.appid" class="border-b last:border-b-0">
                        <td class="w-10 py-2"><GameIcon :appid="g.appid" :icon="g.icon" :name="g.name" /></td><td>{{ g.name }}</td>
                        <td class="text-right">{{ g.days }}</td><td class="hidden text-right sm:table-cell">{{ g.hidden ? t('约 {d}', { d: duration(g.hidden) }) : '–' }}</td><td class="text-right whitespace-nowrap">{{ duration(g.seconds) }}</td>
                    </tr>
                </tbody>
            </table>
        </section>
        <section v-if="library.length">
            <h2 class="mb-2 text-base font-semibold">{{ t('Steam 上累计玩得最多') }}</h2>
            <table class="w-full">
                <tbody>
                    <tr v-for="g in library" :key="g.appid" class="border-b last:border-b-0"><td class="w-10 py-2"><GameIcon :appid="g.appid" :icon="g.icon" :name="g.name" /></td><td>{{ g.name }}</td><td class="text-right whitespace-nowrap">{{ duration(g.minutes * 60) }}</td></tr>
                </tbody>
            </table>
        </section>
        <section v-if="active.length">
            <h2 class="mb-1 text-base font-semibold">{{ t('和好友比一比') }}</h2>
            <p class="text-muted-foreground mb-3">{{ t('按 Steam 总时长的增长计算，隐身时玩的也算在内。') }}</p>
            <ol>
                <li v-for="(p, i) in all ? active : active.slice(0, 10)" :key="p.steamid">
                    <RouterLink :to="`/u/${p.steamid}`" class="hover:bg-accent flex items-center gap-3 rounded-md px-2 py-2">
                        <span class="text-muted-foreground w-5 text-right">{{ i + 1 }}</span>
                        <Person :person="p" size="size-8" />
                        <span class="min-w-0 flex-1">
                            <span class="flex justify-between gap-3"><span :class="['truncate', p.steamid === store.target.steamid ? 'font-semibold' : '']">{{ p.name }}</span><span class="whitespace-nowrap">{{ duration(p.minutes * 60) }}</span></span>
                            <span class="mt-1 flex items-center gap-3">
                                <span class="h-1.5 flex-1"><span class="block h-full min-w-1 rounded-full" :style="{ width: `${(p.minutes / longest) * 100}%`, background: p.steamid === store.target.steamid ? 'var(--series-1)' : 'var(--idle)' }" /></span>
                                <span class="text-muted-foreground w-32 truncate text-right text-xs sm:w-44">{{ p.top?.name }}</span>
                            </span>
                        </span>
                    </RouterLink>
                </li>
            </ol>
            <Button v-if="active.length > 10" variant="ghost" size="sm" class="mt-2" @click="all = !all">{{ all ? t('收起') : t('显示全部 {n} 人', { n: active.length }) }}</Button>
        </section>
    </div>
</template>
