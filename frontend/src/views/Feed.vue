<script setup>
    import { ref } from 'vue';
    import AddTarget from '@/components/AddTarget.vue';
    import EventList from '@/components/EventList.vue';
    import GameIcon from '@/components/GameIcon.vue';
    import Person from '@/components/Person.vue';
    import { FILTERS } from '@/lib/events';
    import { statusColor, statusText } from '@/lib/format';
    import { useStore } from '@/store';

    const store = useStore();
    const kinds = ref('');
    const scope = ref(true);
    const chip = (on) => ['rounded-full border px-3 py-1 whitespace-nowrap', on ? 'bg-primary text-primary-foreground border-primary' : 'hover:bg-accent'];
</script>

<template>
    <h1 class="sr-only">动态</h1>
    <section v-if="store.loaded && !store.targets.length" class="py-10">
        <h2 class="mb-1 text-lg font-semibold">先添加一个目标</h2>
        <p class="text-muted-foreground mb-4">他的好友会自动加入监控。</p>
        <AddTarget />
    </section>
    <template v-else>
        <ul class="mb-5 divide-y rounded-md border">
            <li v-for="p in store.targets" :key="p.steamid">
                <RouterLink :to="`/u/${p.steamid}`" class="hover:bg-accent flex items-center gap-3 p-3">
                    <Person :person="p" size="size-12" />
                    <span class="min-w-0 flex-1">
                        <span class="block truncate text-base font-semibold">{{ p.name }}</span>
                        <span :class="['block truncate', statusColor(p)]">{{ statusText(p, store.now) }}</span>
                    </span>
                    <GameIcon v-if="p.game" :appid="p.appid" :icon="p.icon" />
                </RouterLink>
            </li>
        </ul>
        <div class="mb-2 flex flex-wrap items-center gap-2" role="group" aria-label="筛选动态">
            <button type="button" :class="chip(scope)" :aria-pressed="scope" @click="scope = !scope">只看目标</button>
            <span class="bg-border h-5 w-px" aria-hidden="true" />
            <button v-for="f in FILTERS" :key="f.key" type="button" :class="chip(kinds === f.key)" :aria-pressed="kinds === f.key" @click="kinds = f.key">{{ f.label }}</button>
        </div>
        <!-- 只有一个目标时，每行不必重复他的名字 -->
        <EventList :kinds="kinds" :targets="scope" :steamid="scope && store.targets.length === 1 ? store.targets[0].steamid : ''" />
    </template>
</template>
