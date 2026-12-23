<script setup>
    import { computed, defineAsyncComponent, onMounted, ref } from 'vue';
    import Person from '@/components/Person.vue';
    import { Badge } from '@/components/ui/badge';
    import { Button } from '@/components/ui/button';
    import { Input } from '@/components/ui/input';
    import { Skeleton } from '@/components/ui/skeleton';
    import { api } from '@/lib/api';
    import { day, duration, statusColor, statusText } from '@/lib/format';
    import { t } from '@/lib/i18n';
    import { useStore } from '@/store';

    const FriendGraph = defineAsyncComponent(() => import('@/components/FriendGraph.vue'));
    const store = useStore();
    const id = store.target?.steamid;
    const view = ref('list');
    const rows = ref(null);
    const graph = ref(null);
    const error = ref('');
    const search = ref('');
    const tag = ref('');
    const order = ref('status');
    const VIEWS = [['list', '列表'], ['graph', '关系图']];
    const RANK = { game: 0, online: 1, offline: 2, unknown: 3 };
    const field = 'border-input bg-background h-9 rounded-md border px-2';

    const live = computed(() => Object.fromEntries(store.everyone.map((p) => [p.steamid, p])));
    const tags = computed(() => [...new Set((rows.value ?? []).flatMap((f) => f.tags))].sort());
    const list = computed(() => {
        const q = search.value.trim().toLowerCase();
        const by = {
            status: (a, b) => RANK[a.now.status] - RANK[b.now.status] || (b.now.last_active ?? 0) - (a.now.last_active ?? 0),
            together: (a, b) => b.together - a.together, mutual: (a, b) => b.mutual - a.mutual,
            newest: (a, b) => (b.since ?? 0) - (a.since ?? 0), name: (a, b) => (a.name ?? '').localeCompare(b.name ?? '')
        };
        return (rows.value ?? []).filter((f) => !f.removed_at).map((f) => ({ ...f, now: live.value[f.steamid] ?? { status: 'unknown' } }))
            .filter((f) => (!q || [f.name, f.note, f.now.game, ...f.tags].some((s) => s?.toLowerCase().includes(q)))
                && (!tag.value || f.tags.includes(tag.value)))
            .sort(by[order.value]);
    });

    onMounted(async () => {
        try {
            [rows.value, graph.value] = await Promise.all([api(`/profiles/${id}/friends`), api(`/targets/${id}/graph`)]);
        } catch (err) {
            error.value = err.message;
        }
    });
</script>

<template>
    <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 class="text-xl font-semibold">{{ t('好友') }}<span v-if="rows" class="text-muted-foreground ml-2 text-base font-normal">{{ rows.filter((f) => !f.removed_at).length }}</span></h1>
        <div class="flex gap-2" role="group" :aria-label="t('显示方式')">
            <Button v-for="[k, text] in VIEWS" :key="k" size="sm" :variant="view === k ? 'default' : 'outline'" :aria-pressed="view === k" @click="view = k">{{ t(text) }}</Button>
        </div>
    </div>
    <p v-if="error" role="alert" class="text-destructive">{{ error }}</p>
    <Skeleton v-if="!graph && !error" class="h-60 w-full" />
    <template v-else-if="graph && view === 'list'">
        <div class="mb-3 flex flex-wrap gap-2">
            <Input v-model="search" type="search" class="w-full sm:w-64" :placeholder="t('搜索名字、备注、标签或游戏')" :aria-label="t('搜索名字、备注、标签或游戏')" />
            <select v-if="tags.length" v-model="tag" :class="field" :aria-label="t('标签')"><option value="">{{ t('全部标签') }}</option><option v-for="x in tags" :key="x">{{ x }}</option></select>
            <select v-model="order" :class="field" :aria-label="t('排序')"><option value="status">{{ t('按在线状态') }}</option><option value="together">{{ t('按一起玩的时间') }}</option><option value="mutual">{{ t('按共同好友') }}</option><option value="newest">{{ t('按成为好友的时间') }}</option><option value="name">{{ t('按名字') }}</option></select>
        </div>
        <p v-if="!list.length" class="text-muted-foreground py-8 text-center">{{ rows.length ? t('没有匹配的人') : t('好友列表未公开，或还没读到。') }}</p>
        <table v-else class="w-full">
            <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium">{{ t('好友') }}</th><th class="text-right font-medium">{{ t('一起玩') }}</th><th class="hidden text-right font-medium sm:table-cell">{{ t('共同好友') }}</th><th class="hidden pl-6 text-right font-medium sm:table-cell">{{ t('成为好友') }}</th></tr></thead>
            <tbody>
                <tr v-for="f in list" :key="f.steamid" class="border-b last:border-b-0">
                    <td class="py-2 pr-3">
                        <RouterLink :to="`/u/${f.steamid}`" class="group flex items-center gap-3">
                            <Person :person="{ ...f, status: f.now.status }" />
                            <span class="min-w-0">
                                <span class="font-medium break-all group-hover:underline">{{ f.name ?? f.steamid }}</span><Badge v-for="x in f.tags" :key="x" variant="secondary" class="ml-1.5">{{ x }}</Badge>
                                <span :class="['block text-xs', statusColor(f.now)]">{{ statusText(f.now, store.now) }}</span>
                                <span v-if="f.note" class="text-muted-foreground line-clamp-1 text-xs">{{ f.note }}</span>
                            </span>
                        </RouterLink>
                    </td>
                    <td class="text-right whitespace-nowrap">{{ f.together && f.tier !== 'clue' ? duration(f.together) : '–' }}</td>
                    <td class="hidden text-right sm:table-cell">{{ f.friends_public ? f.mutual : f.friends_public === 0 ? t('未公开') : '–' }}</td>
                    <td class="text-muted-foreground hidden pl-6 text-right whitespace-nowrap sm:table-cell">{{ f.since ? day(f.since) : '–' }}</td>
                </tr>
            </tbody>
        </table>
    </template>
    <FriendGraph v-else-if="graph" :data="graph" :people="live" />
</template>
