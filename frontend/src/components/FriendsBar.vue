<script setup>
    import { computed, ref } from 'vue';
    import { Input } from '@/components/ui/input';
    import { statusColor, statusText } from '@/lib/format';
    import { useStore } from '@/store';
    import Person from './Person.vue';

    const store = useStore();
    const search = ref('');
    const GROUPS = [['game', '游戏中'], ['online', '在线'], ['offline', '离线'], ['unknown', '未知']];
    const groups = computed(() => {
        const q = search.value.trim().toLowerCase();
        const list = store.people.filter((p) => !q || p.name.toLowerCase().includes(q) || p.game?.toLowerCase().includes(q));
        return GROUPS.map(([key, label]) => ({
            key, label,
            people: list.filter((p) => p.status === key)
                .sort((a, b) => (key === 'offline' ? (b.last_active ?? 0) - (a.last_active ?? 0) : (a.game ?? '').localeCompare(b.game ?? '')))
        })).filter((g) => g.people.length);
    });
</script>

<template>
    <div class="flex h-full min-h-0 flex-col">
        <div class="p-3"><Input v-model="search" type="search" :placeholder="t('搜索好友或游戏')" :aria-label="t('搜索好友或游戏')"  /></div>
        <h2 v-if="store.target" class="truncate px-4 font-semibold">{{ store.reading ? t('读取中…') : t('{name} 和好友', { name: store.target.name }) }}</h2>
        <div class="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
            <p v-if="store.loaded && !groups.length" class="text-muted-foreground px-2 py-6">{{ search ? t('没有匹配的人') : t('还没有好友数据') }}</p>
            <section v-for="g in groups" :key="g.key">
                <h3 class="text-muted-foreground px-2 pt-3 pb-1 font-medium">{{ t(g.label) }} {{ g.people.length }}</h3>
                <RouterLink
                    v-for="p in g.people"
                   :key="p.steamid"
                   :to="`/u/${p.steamid}`"
                    class="hover:bg-accent flex items-center gap-3 rounded-md px-2 py-1.5"
                    active-class="bg-accent">
                    <Person :person="p" />
                    <span class="min-w-0 flex-1">
                        <span class="block truncate font-medium">{{ p.name }}<span v-if="p.steamid === store.target.steamid" class="text-muted-foreground ml-1.5 font-normal">{{ t('目标') }}</span></span>
                        <span :class="['block truncate text-xs', statusColor(p)]">{{ statusText(p, store.now) }}</span>
                    </span>
                </RouterLink>
            </section>
        </div>
    </div>
</template>
