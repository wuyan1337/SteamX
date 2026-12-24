<script setup>
    import { ExternalLink } from '@lucide/vue';
    import { onMounted, onUnmounted, ref } from 'vue';
    import { Button } from '@/components/ui/button';
    import { api } from '@/lib/api';
    import { sourceName } from '@/lib/cs2';
    import { day, duration } from '@/lib/format';
    import { t } from '@/lib/i18n';
    import LeetifyBadge from './LeetifyBadge.vue';
    import LoadState from './LoadState.vue';
    import Person from './Person.vue';

    const props = defineProps({ steamid: { type: String, required: true } });
    const data = ref(null);
    const error = ref('');
    let timer = 0;
    let gone = false;

    async function load() {
        clearTimeout(timer);
        error.value = '';
        try {
            data.value = await api(`/profiles/${props.steamid}/cs2/teammates`);
            error.value = data.value.error ? t(data.value.error) : '';
            if (data.value.busy && !gone) timer = setTimeout(load, 5000);
        } catch (err) {
            error.value = err.message;
        }
    }
    onMounted(load);
    onUnmounted(() => {
        gone = true;
        clearTimeout(timer);
    });
    const platforms = (p) => Object.entries(p.platforms).map(([k, name]) => (name ? `${sourceName(k)}：${name}` : sourceName(k))).join(' · ');
</script>

<template>
    <LoadState v-if="!data" :error="error" @retry="load" />
    <section v-else class="my-4">
        <div class="mb-1 flex flex-wrap items-center justify-between gap-3">
            <h2 class="font-semibold">{{ t('最近 {n} 场里同队 2 场以上的人', { n: data.total }) }}</h2><LeetifyBadge :steamid="steamid" />
        </div>
        <p v-if="error" role="alert" class="text-warn my-3 flex items-center gap-3">{{ error }}<Button variant="outline" size="sm" @click="load">{{ t('重试') }}</Button></p>
        <p v-else-if="data.busy" role="status" class="text-muted-foreground my-3">{{ t('正在逐场读取，已读 {a} / {b} 场', { a: data.read, b: data.total }) }}</p>
        <p v-if="!data.people.length && !data.busy && !error" class="text-muted-foreground py-6">{{ t('没有同队 2 场以上的人。') }}</p>
        <table v-if="data.people.length" class="w-full tabular-nums">
            <thead class="text-muted-foreground text-left">
                <tr class="border-b">
                    <th class="py-2 font-medium">{{ t('队友') }}</th><th class="pl-4 text-right whitespace-nowrap font-medium">{{ t('场次') }}</th><th class="pl-4 text-right whitespace-nowrap font-medium">{{ t('胜率') }}</th>
                    <th class="hidden pl-4 text-right whitespace-nowrap font-medium sm:table-cell">{{ t('估计时长') }}</th><th class="hidden pl-4 text-right whitespace-nowrap font-medium sm:table-cell">{{ t('最近同队') }}</th><th class="w-8"><span class="sr-only">Steam</span></th>
                </tr>
            </thead>
            <tbody>
                <tr v-for="p in data.people" :key="p.steamid" class="border-b last:border-b-0">
                    <td class="py-2 pr-2">
                        <div class="flex items-center gap-3">
                            <Person :person="p" size="size-8" :dot="false" />
                            <div class="min-w-0">
                                <RouterLink v-if="p.tracked" :to="`/u/${p.steamid}`" class="font-medium break-all hover:underline">{{ p.name }}</RouterLink><span v-else class="font-medium break-all">{{ p.name }}</span>
                                <span v-if="platforms(p)" class="text-muted-foreground block text-[13px] break-all">{{ platforms(p) }}</span>
                            </div>
                        </div>
                    </td>
                    <td class="pl-4 text-right whitespace-nowrap">{{ p.matches }}</td><td class="pl-4 text-right whitespace-nowrap">{{ Math.round((p.wins / p.matches) * 100) }}%</td>
                    <td class="hidden pl-4 text-right whitespace-nowrap sm:table-cell">{{ duration(p.seconds) }}</td><td class="text-muted-foreground hidden pl-4 text-right whitespace-nowrap sm:table-cell">{{ day(p.last) }}</td>
                    <td class="pl-4 text-right whitespace-nowrap"><a :href="`https://steamcommunity.com/profiles/${p.steamid}`" target="_blank" rel="noreferrer" :title="t('Steam 主页')" :aria-label="t('Steam 主页')" class="text-muted-foreground hover:text-foreground inline-flex p-1"><ExternalLink class="size-4" aria-hidden="true" /></a></td>
                </tr>
            </tbody>
        </table>
    </section>
</template>
