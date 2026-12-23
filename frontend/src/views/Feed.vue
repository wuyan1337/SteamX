<script setup>
    import { ref } from 'vue';
    import EventList from '@/components/EventList.vue';
    import GameIcon from '@/components/GameIcon.vue';
    import Person from '@/components/Person.vue';
    import { FILTERS } from '@/lib/events';
    import { statusColor, statusText } from '@/lib/format';
    import { useStore } from '@/store';

    const store = useStore();
    const kinds = ref('');
    const withFriends = ref(false);
    const chip = (on) => ['rounded-full border px-3 py-1 whitespace-nowrap', on ? 'bg-primary text-primary-foreground border-primary' : 'hover:bg-accent'];
</script>

<template>
    <h1 class="sr-only">{{ t('动态') }}</h1>
    <template v-if="store.target">
        <RouterLink :to="`/u/${store.target.steamid}`" class="hover:bg-accent mb-5 flex items-center gap-3 rounded-md border p-3">
            <Person :person="store.target" size="size-12" />
            <span class="min-w-0 flex-1">
                <span class="block truncate text-base font-semibold">{{ store.reading ? t('正在读取资料…') : store.target.name }}</span>
                <span :class="['block truncate', statusColor(store.target)]">{{ statusText(store.target, store.now) }}</span>
            </span>
            <GameIcon v-if="store.target.game" :appid="store.target.appid" :icon="store.target.icon" />
        </RouterLink>
        <div class="mb-2 flex flex-wrap items-center gap-2" role="group" :aria-label="t('筛选动态')" >
            <button type="button" :class="chip(!withFriends)" :aria-pressed="!withFriends" @click="withFriends = false">{{ t('只看目标') }}</button>
            <button type="button" :class="chip(withFriends)" :aria-pressed="withFriends" @click="withFriends = true">{{ t('目标和好友') }}</button>
            <span class="bg-border h-5 w-px" aria-hidden="true" />
            <button v-for="f in FILTERS" :key="f.key" type="button" :class="chip(kinds === f.key)" :aria-pressed="kinds === f.key" @click="kinds = f.key">{{ t(f.label) }}</button>
        </div>
        <EventList :kinds="kinds" :steamid="withFriends ? '' : store.target.steamid" :circle="withFriends ? store.target.steamid : ''" />
    </template>
</template>
