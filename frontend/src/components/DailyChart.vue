<script setup>
    import { computed, ref } from 'vue';
    import { duration } from '@/lib/format';
    import { t } from '@/lib/i18n';
    import { OTHER } from '@/lib/palette';
    import Tip from './Tip.vue';

    const props = defineProps({ days: { type: Array, required: true }, games: { type: Array, required: true }, colors: { type: Object, required: true } });
    const tip = ref(null);
    const names = computed(() => Object.fromEntries(props.games.map((g) => [String(g.appid), g.name])));

    const bars = computed(() => props.days.map((d) => {
        const parts = [];
        let other = 0;
        for (const g of props.games) {
            const s = d.games[g.appid] ?? 0;
            if (!s) continue;
            if (props.colors[g.appid]) parts.push({ key: String(g.appid), name: g.name, color: props.colors[g.appid], seconds: s });
            else other += s;
        }
        if (other) parts.push({ key: 'other', name: t('其他游戏'), color: OTHER, seconds: other });
        const date = new Date(`${d.day}T00:00`);
        return { ...d, parts, total: parts.reduce((n, p) => n + p.seconds, 0), label: `${date.getMonth() + 1}/${date.getDate()}` };
    }));
    const top = computed(() => {
        const hours = Math.max(...bars.value.map((b) => b.total)) / 3600;
        return [1, 2, 4, 6, 8, 12, 16, 24].find((h) => h >= hours) ?? 24;
    });
    const ticks = computed(() => [top.value, top.value / 2, 0]);
    const every = computed(() => Math.ceil(bars.value.length / 8));
    const legend = computed(() => {
        const seen = new Map();
        for (const b of bars.value) for (const p of b.parts) seen.set(p.key, p);
        return [...seen.values()].sort((a, b) => (a.key === 'other') - (b.key === 'other'));
    });

    function show(event, bar) {
        const box = event.currentTarget.getBoundingClientRect();
        tip.value = { bar, x: Math.min(Math.max(box.left + box.width / 2, 140), innerWidth - 140), y: box.top + 20 };
    }
</script>

<template>
    <figure>
        <ul class="mb-3 flex flex-wrap gap-x-4 gap-y-1.5" :aria-label="t('图例')">
            <li v-for="p in legend" :key="p.key" class="flex items-center gap-1.5"><span class="size-3 rounded-[3px]" :style="{ background: p.color }" />{{ names[p.key] ?? p.name }}</li>
        </ul>
        <div class="flex gap-2">
            <div class="text-muted-foreground relative h-48 w-14 shrink-0 text-right text-xs" aria-hidden="true">
                <span v-for="h in ticks" :key="h" class="absolute right-0 -translate-y-1/2 whitespace-nowrap" :style="{ top: `${100 - (h / top) * 100}%` }">{{ h ? t('{n} 小时', { n: h }) : 0 }}</span>
            </div>
            <div class="relative h-48 min-w-0 flex-1">
                <span v-for="h in ticks" :key="h" class="absolute inset-x-0 border-t" :style="{ top: `${100 - (h / top) * 100}%` }" aria-hidden="true" />
                <div class="absolute inset-0 flex">
                    <button
                        v-for="b in bars" :key="b.day" type="button"
                        class="group flex h-full min-w-0 flex-1 flex-col justify-end px-px sm:px-0.5"
                       :aria-label="`${b.label} ${b.tracked ? duration(b.total) : t('当时还没开始记录')}`"
                        @pointerenter="show($event, b)" @pointerleave="tip = null" @focus="show($event, b)" @blur="tip = null">
                        <span class="mx-auto flex h-full w-full max-w-8 flex-col-reverse gap-0.5 group-hover:brightness-110">
                            <span v-for="(p, i) in b.parts" :key="p.key" :class="['block w-full shrink-0', i === b.parts.length - 1 ? 'rounded-t' : '']" :style="{ height: `calc(${(p.seconds / 3600 / top) * 100}% - 2px)`, minHeight: '1px', background: p.color }" />
                        </span>
                    </button>
                </div>
            </div>
        </div>
        <div class="text-muted-foreground mt-1.5 ml-16 flex text-xs" aria-hidden="true">
            <span v-for="(b, i) in bars" :key="b.day" class="min-w-0 flex-1 text-center whitespace-nowrap"><span v-if="i % every === 0" class="-mx-4">{{ b.label }}</span></span>
        </div>
        <Tip :at="tip">
            <p class="font-semibold">{{ tip.bar.tracked ? duration(tip.bar.total) : t('当时还没开始记录') }}</p>
            <p class="text-muted-foreground">{{ tip.bar.label }}</p>
            <p v-for="p in tip.bar.parts" :key="p.key" class="flex items-center gap-2"><span class="h-0.5 w-3" :style="{ background: p.color }" /><span class="font-medium">{{ duration(p.seconds) }}</span><span class="text-muted-foreground truncate">{{ p.name }}</span></p>
        </Tip>
    </figure>
</template>
