<script setup>
    import { computed, defineAsyncComponent, onMounted, ref } from 'vue';
    import { toast } from 'vue-sonner';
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
    const groups = ref(null);
    const error = ref('');
    const search = ref('');
    const circle = ref('');
    const tag = ref('');
    const order = ref('status');
    const editing = ref(false);
    const VIEWS = [['list', '列表'], ['circles', '圈子'], ['graph', '关系图']];
    const RANK = { game: 0, online: 1, offline: 2, unknown: 3 };
    const field = 'border-input bg-background h-9 rounded-md border px-2';

    const live = computed(() => Object.fromEntries(store.everyone.map((p) => [p.steamid, p])));
    const titles = computed(() => Object.fromEntries((groups.value?.circles ?? []).map((c) => [c.id, c.name || t('{name} 的圈子', { name: c.hub ?? '' })])));
    const home = computed(() => Object.fromEntries((groups.value?.circles ?? []).flatMap((c) => c.members.map((m) => [m, c.id]))));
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
                && (!circle.value || home.value[f.steamid] === circle.value) && (!tag.value || f.tags.includes(tag.value)))
            .sort(by[order.value]);
    });

    async function edit(body) {
        try {
            groups.value = { ...groups.value, ...(await api(`/targets/${id}/circles`, { method: 'POST', body })) };
        } catch (err) {
            toast.error(err.message);
        }
    }
    const move = (friend, value) => (value === 'new' ? edit({ action: 'create', friend }) : edit({ action: 'move', friend, circle: value ? Number(value) : null }));
    onMounted(async () => {
        try {
            [rows.value, groups.value] = await Promise.all([api(`/profiles/${id}/friends`), api(`/targets/${id}/circles`)]);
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
    <Skeleton v-if="!groups && !error" class="h-60 w-full" />
    <template v-else-if="groups && view === 'list'">
        <div class="mb-3 flex flex-wrap gap-2">
            <Input v-model="search" type="search" class="w-full sm:w-64" :placeholder="t('搜索名字、备注、标签或游戏')" :aria-label="t('搜索名字、备注、标签或游戏')" />
            <select v-if="groups.circles.length" v-model="circle" :class="field" :aria-label="t('圈子')"><option value="">{{ t('全部圈子') }}</option><option v-for="c in groups.circles" :key="c.id" :value="c.id">{{ titles[c.id] }}</option></select>
            <select v-if="tags.length" v-model="tag" :class="field" :aria-label="t('标签')"><option value="">{{ t('全部标签') }}</option><option v-for="x in tags" :key="x">{{ x }}</option></select>
            <select v-model="order" :class="field" :aria-label="t('排序')"><option value="status">{{ t('按在线状态') }}</option><option value="together">{{ t('按一起玩的时间') }}</option><option value="mutual">{{ t('按共同好友') }}</option><option value="newest">{{ t('按成为好友的时间') }}</option><option value="name">{{ t('按名字') }}</option></select>
        </div>
        <p v-if="!list.length" class="text-muted-foreground py-8 text-center">{{ rows.length ? t('没有匹配的人') : t('好友列表未公开，或还没读到。') }}</p>
        <table v-else class="w-full">
            <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium">{{ t('好友') }}</th><th class="hidden font-medium md:table-cell">{{ t('圈子') }}</th><th class="text-right font-medium">{{ t('一起玩') }}</th><th class="hidden text-right font-medium sm:table-cell">{{ t('共同好友') }}</th><th class="hidden pl-6 text-right font-medium sm:table-cell">{{ t('成为好友') }}</th></tr></thead>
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
                    <td class="text-muted-foreground hidden max-w-40 truncate md:table-cell">{{ titles[home[f.steamid]] ?? '–' }}</td>
                    <td class="text-right whitespace-nowrap">{{ f.together && f.tier !== 'clue' ? duration(f.together) : '–' }}</td>
                    <td class="hidden text-right sm:table-cell">{{ f.friends_public ? f.mutual : f.friends_public === 0 ? t('未公开') : '–' }}</td>
                    <td class="text-muted-foreground hidden pl-6 text-right whitespace-nowrap sm:table-cell">{{ f.since ? day(f.since) : '–' }}</td>
                </tr>
            </tbody>
        </table>
    </template>
    <template v-else-if="groups && view === 'circles'">
        <div class="mb-5 flex flex-wrap items-center justify-between gap-3">
            <p class="text-muted-foreground">{{ groups.edited ? t('按你改过的分组显示，新好友会自动归到认识人最多的圈子。') : t('按好友之间互相认识的情况自动分组。') }}</p>
            <div class="flex gap-2"><Button v-if="groups.edited && editing" variant="ghost" size="sm" @click="edit({ action: 'reset' })">{{ t('恢复自动分组') }}</Button><Button variant="outline" size="sm" :aria-pressed="editing" @click="editing = !editing">{{ editing ? t('完成') : t('调整分组') }}</Button></div>
        </div>
        <section v-for="c in [...groups.circles, { id: 0, members: groups.rest }].filter((c) => c.members.length)" :key="c.id" class="mb-8">
            <h2 class="mb-2 flex items-center gap-2 font-semibold">
                <Input v-if="editing && c.id" class="max-w-64" :model-value="c.name ?? ''" :placeholder="titles[c.id]" :aria-label="t('圈子名字')" maxlength="40" @change="edit({ action: 'rename', circle: c.id, name: $event.target.value })" />
                <template v-else>{{ c.id ? titles[c.id] : t('没有分到圈子') }}</template><span class="text-muted-foreground font-normal">{{ c.members.length }}</span>
            </h2>
            <ul :class="['grid grid-cols-1 gap-x-4 sm:grid-cols-2', editing ? '' : 'xl:grid-cols-3']">
                <li v-for="m in c.members" :key="m" class="flex items-center gap-2 py-1">
                    <RouterLink :to="`/u/${m}`" class="hover:bg-accent flex min-w-0 flex-1 items-center gap-3 rounded-md p-1.5">
                        <Person :person="live[m] ?? { name: m }" />
                        <span class="min-w-0"><span class="block truncate font-medium">{{ live[m]?.name ?? m }}</span><span v-if="live[m]" :class="['block truncate text-xs', statusColor(live[m])]">{{ statusText(live[m], store.now) }}</span></span>
                    </RouterLink>
                    <select v-if="editing" :class="[field, 'w-36']" :value="c.id || ''" :aria-label="t('把 {name} 移到', { name: live[m]?.name ?? m })" @change="move(m, $event.target.value)">
                        <option v-for="o in groups.circles" :key="o.id" :value="o.id">{{ titles[o.id] }}</option><option value="">{{ t('不分组') }}</option><option value="new">{{ t('新圈子') }}</option>
                    </select>
                </li>
            </ul>
        </section>
    </template>
    <FriendGraph v-else-if="groups" :data="groups" :people="live" :titles="titles" />
</template>
