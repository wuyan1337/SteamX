<script setup>
    import { t } from '@/lib/i18n';
    import { computed, ref } from 'vue';
    import { clock, dayLabel, dayShort, dayStart, daySuffix, duration } from '@/lib/format';
    import { OTHER } from '@/lib/palette';
    import Tip from './Tip.vue';

    const props = defineProps({
        data: { type: Object, required: true },
        days: { type: Number, required: true },
        colors: { type: Object, required: true }
    });
    const GAP = 180;
    const tip = ref(null);

    /** 合并相邻的同类采样；离线不画，未监控画斜纹。 */
    const segments = computed(() => {
        const out = [];
        const { spans, hidden, now } = props.data;
        for (const s of spans) {
            const type = s.state === 0 ? 'offline' : s.game || s.appid ? 'game' : 'online';
            const last = out.at(-1);
            if (last && s.start - last.end > GAP) out.push({ type: 'unknown', start: last.end, end: s.start });
            if (last && last.type === type && last.appid === s.appid && s.start - last.end <= GAP) last.end = s.end;
            else out.push({ type, start: last && s.start - last.end <= GAP ? last.end : s.start, end: s.end, appid: s.appid, game: s.game });
        }
        if (out.length && now - out.at(-1).end > GAP) out.push({ type: 'unknown', start: out.at(-1).end, end: now });
        return [
            ...out.filter((s) => s.type !== 'offline'),
            ...hidden.map((h) => ({ type: 'hidden', start: h.start, end: h.end, online: h.online, open: h.open, appid: h.appid && String(h.appid), game: h.game ?? t('某个游戏') }))
        ];
    });

    const nextDay = (day) => {
        const d = new Date(day * 1000);
        return new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1).getTime() / 1000;
    };

    const rows = computed(() => {
        const first = props.data.spans[0]?.start;
        const out = [];
        let day = dayStart(props.data.now);
        for (let i = 0; i < props.days; i++) {
            const end = nextDay(day);
            if (first === undefined || end <= first) break;
            const parts = segments.value
                .filter((s) => s.end > day && s.start < end)
                .map((s) => ({ ...s, from: Math.max(s.start, day), to: Math.min(s.end, end) }));
            if (first > day) parts.unshift({ type: 'unknown', start: day, end: first, from: day, to: first });
            const sum = (type) => parts.filter((p) => p.type === type).reduce((n, p) => n + p.to - p.from, 0);
            out.push({ day, end, parts, game: sum('game') + sum('hidden'), hidden: sum('hidden'), unknown: sum('unknown') });
            day = dayStart(day - 3600);
        }
        return out;
    });

    const sessions = computed(() =>
        segments.value.filter((s) => (s.type === 'game' || s.type === 'hidden') && s.end >= (rows.value.at(-1)?.day ?? 0))
            .sort((a, b) => b.start - a.start));
    const legend = computed(() => {
        const seen = new Map();
        for (const s of sessions.value) {
            const key = props.colors[s.appid] ? s.appid : 'other';
            const item = seen.get(key) ?? { key, name: key === 'other' ? t('其他游戏') : s.game, color: color(s), seconds: 0 };
            item.seconds += s.end - s.start;
            seen.set(key, item);
        }
        return [...seen.values()].sort((a, b) => b.seconds - a.seconds);
    });

    function color(s) {
        return props.colors[s.appid] ?? OTHER;
    }
    const NAMES = { online: '在线，没在玩游戏', unknown: '未监控' };
    const label = (s) => (NAMES[s.type] ? t(NAMES[s.type]) : s.type === 'hidden' ? t(s.online ? '{game}（没显示游戏，推断）' : '{game}（隐身，推断）', { game: s.game }) : s.game);
    const length = (s) => (s.open ? t('至少 {d}', { d: duration(s.end - s.start) }) : s.type === 'hidden' ? t('约 {d}', { d: duration(s.end - s.start) }) : duration(s.end - s.start));
    const span = (s) => `${clock(s.start)}–${s.open ? t('可能还在玩') : clock(s.end)} · ${length(s)}`;
    const style = (s, row) => ({
        left: `${((s.from - row.day) / (row.end - row.day)) * 100}%`,
        width: `max(${((s.to - s.from) / (row.end - row.day)) * 100}%, 2px)`
    });

    function show(event, s) {
        const box = event.currentTarget.getBoundingClientRect();
        const x = event.clientX || box.left + box.width / 2;
        tip.value = { s, x: Math.min(Math.max(x, 130), innerWidth - 130), y: box.top };
    }
</script>

<template>
    <div>
        <p v-if="!rows.length" class="text-muted-foreground py-6">{{ t('还没有采样数据，等一两分钟再看。') }}</p>
        <template v-else>
            <ul class="mb-3 flex flex-wrap gap-x-4 gap-y-1.5" :aria-label="t('图例')" >
                <li v-for="g in legend" :key="g.key" class="flex items-center gap-1.5">
                    <span class="size-3 rounded-[3px]" :style="{ background: g.color }" />{{ g.name }}
                    <span class="text-muted-foreground">{{ duration(g.seconds) }}</span>
                </li>
                <li class="flex items-center gap-1.5"><span class="h-1.5 w-3 rounded-full bg-(--idle)" />{{ t('在线') }}</li>
                <li class="flex items-center gap-1.5"><span class="hatch-hidden size-3 rounded-[3px] bg-(--series-other)" />{{ t('隐身（推断）') }}</li>
                <li class="flex items-center gap-1.5"><span class="hatch-unknown size-3 rounded-[3px] border" />{{ t('未监控') }}</li>
            </ul>
            <div class="grid grid-cols-[4.5rem_1fr] items-center gap-x-3 sm:grid-cols-[7.5rem_1fr_6.5rem]">
                <template v-for="row in rows" :key="row.day">
                    <span class="text-muted-foreground whitespace-nowrap">{{ dayShort(row.day) }}<span class="ml-1 hidden sm:inline">{{ daySuffix(row.day) }}</span></span>
                    <div class="relative h-9 border-b">
                        <button
                            v-for="(s, i) in row.parts"
                           :key="i"
                            type="button"
                            class="absolute inset-y-0 flex items-center border-r-2 border-background hover:brightness-110"
                           :style="style(s, row)"
                           :aria-label="`${dayLabel(row.day)} ${label(s)} ${span(s)}`"
                           :tabindex="s.type === 'unknown' ? -1 : 0"
                            @pointerenter="show($event, s)"
                            @pointerleave="tip = null"
                            @focus="show($event, s)"
                            @blur="tip = null">
                            <span
                               :class="['block w-full', { unknown: 'hatch-unknown h-6', online: 'h-1.5 rounded-full bg-(--idle)', game: 'h-6 rounded', hidden: 'hatch-hidden h-6 rounded' }[s.type]]"
                               :style="s.type === 'game' || s.type === 'hidden' ? { backgroundColor: color(s) } : {}" />
                        </button>
                    </div>
                    <span class="hidden text-right sm:block" :title="row.hidden ? t('其中隐身推断约 {d}', { d: duration(row.hidden) }) : undefined">
                        {{ row.game >= 60 ? duration(row.game) : row.unknown > 600 ? t('没记录到') : t('没玩') }}
                    </span>
                </template>
                <span />
                <div class="text-muted-foreground flex justify-between pt-1 text-xs" aria-hidden="true">
                    <span v-for="h in [0, 6, 12, 18, 24]" :key="h">{{ h }}:00</span>
                </div>
            </div>

            <h3 class="mt-6 mb-1 font-semibold">{{ t('游玩记录') }}</h3>
            <p v-if="!sessions.length" class="text-muted-foreground py-3">{{ t('这段时间没有记录到游玩。') }}</p>
            <table v-else class="w-full">
                <thead class="text-muted-foreground text-left">
                    <tr class="border-b"><th class="py-2 font-medium">{{ t('游戏') }}</th><th class="font-medium">{{ t('开始') }}</th><th class="font-medium">{{ t('结束') }}</th><th class="text-right font-medium">{{ t('时长') }}</th></tr>
                </thead>
                <tbody>
                    <tr v-for="s in sessions.slice(0, 100)" :key="s.start + s.type" class="border-b last:border-b-0">
                        <td class="py-2 pr-2">
                            <span :class="['mr-2 inline-block size-3 rounded-[3px] align-[-1px]', s.type === 'hidden' ? 'hatch-hidden' : '']" :style="{ backgroundColor: color(s) }" />{{ s.game }}
                            <span v-if="s.type === 'hidden'" class="text-muted-foreground">{{ s.online ? t('没显示游戏，推断') : t('隐身，推断') }}</span>
                        </td>
                        <td class="whitespace-nowrap">{{ dayShort(s.start) }} {{ clock(s.start) }}</td>
                        <td>{{ s.open ? t('可能还在玩') : s.type !== 'hidden' && data.now - s.end < GAP ? t('进行中') : clock(s.end) }}</td>
                        <td class="text-right whitespace-nowrap">{{ length(s) }}</td>
                    </tr>
                </tbody>
            </table>
        </template>
        <Tip :at="tip">
            <p class="font-semibold">{{ span(tip.s) }}</p>
            <p class="text-muted-foreground">{{ label(tip.s) }}</p>
        </Tip>
    </div>
</template>
