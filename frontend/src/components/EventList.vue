<script setup>
    import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
    import { Button } from '@/components/ui/button';
    import { Skeleton } from '@/components/ui/skeleton';
    import { api } from '@/lib/api';
    import { condense } from '@/lib/events';
    import { clock, dayLabel, dayStart } from '@/lib/format';
    import GameIcon from './GameIcon.vue';
    import Person from './Person.vue';

    const props = defineProps({ steamid: { type: String, default: '' }, kinds: { type: String, default: '' }, circle: { type: String, default: '' } });
    const PAGE = 80;
    const rows = ref([]);
    const loading = ref(true);
    const more = ref(false);
    const error = ref('');
    const opened = ref(new Set());
    const toggle = (id) => (opened.value.has(id) ? opened.value.delete(id) : opened.value.add(id));
    let version = 0;

    const query = (extra = {}) => {
        const q = new URLSearchParams({ limit: PAGE, ...extra });
        if (props.steamid) q.set('steamid', props.steamid);
        if (props.kinds) q.set('kinds', props.kinds);
        if (props.circle) q.set('circle', props.circle);
        return `/events?${q}`;
    };

    async function load() {
        const mine = ++version;
        loading.value = true;
        try {
            const data = await api(query());
            if (mine !== version) return;
            rows.value = data;
            more.value = data.length === PAGE;
            error.value = '';
        } catch (err) {
            if (mine === version) error.value = err.message;
        } finally {
            if (mine === version) loading.value = false;
        }
    }

    async function older() {
        const mine = version;
        try {
            const data = await api(query({ before: `${rows.value.at(-1).at}_${rows.value.at(-1).id}` }));
            if (mine !== version) return;
            rows.value.push(...data);
            more.value = data.length === PAGE;
        } catch (err) {
            error.value = err.message;
        }
    }

    /** 已翻页时只补最前面的新条目，不打断阅读。 */
    async function poll() {
        if (loading.value || document.hidden) return;
        const mine = version;
        const data = await api(query()).catch(() => null);
        if (!data || mine !== version) return;
        const all = new Map([...rows.value, ...data].map((e) => [e.id, e]));
        rows.value = [...all.values()].sort((a, b) => b.at - a.at || b.id - a.id);
    }

    const days = computed(() => {
        const out = [];
        for (const e of rows.value) {
            const day = dayStart(e.at);
            if (out.at(-1)?.day !== day) out.push({ day, events: [] });
            out.at(-1).events.push(e);
        }
        return out.map((d) => ({ day: d.day, events: condense(d.events) }));
    });

    watch(() => [props.steamid, props.kinds, props.circle], load);
    let timer;
    onMounted(() => {
        load();
        timer = setInterval(poll, 30000);
    });
    onUnmounted(() => clearInterval(timer));
</script>

<template>
    <div :class="['transition-opacity', loading && rows.length ? 'opacity-50' : '']">
        <p v-if="error" class="text-destructive py-4">{{ error }}</p>
        <div v-if="loading && !rows.length" class="space-y-3 py-2">
            <Skeleton v-for="i in 6" :key="i" class="h-12 w-full" />
        </div>
        <p v-else-if="!rows.length && !error" class="text-muted-foreground py-10 text-center">
            {{ kinds ? t('没有这类动态。') : t('正在读取，稍后就会出现。') }}
        </p>
        <section v-for="d in days" :key="d.day">
            <h2 class="bg-background text-muted-foreground sticky top-0 z-10 py-2 text-sm font-medium">{{ dayLabel(d.day) }}</h2>
            <ol>
                <li v-for="e in d.events" :key="e.id" class="flex gap-3 border-b py-2.5 last:border-b-0">
                    <time class="text-muted-foreground w-11 shrink-0 pt-0.5">{{ clock(e.at) }}</time>
                    <RouterLink v-if="!steamid" :to="`/u/${e.steamid}`" tabindex="-1" aria-hidden="true">
                        <Person :person="e" size="size-8" :dot="false" />
                    </RouterLink>
                    <div class="min-w-0 flex-1">
                        <p class="break-words">
                            <RouterLink v-if="!steamid" :to="`/u/${e.steamid}`" class="mr-1.5 font-semibold hover:underline">{{ e.name }}</RouterLink>
                            <component :is="e.view.icon" class="text-muted-foreground mr-1 inline size-4 align-[-3px]" aria-hidden="true" />
                            <a v-if="e.view.link" :href="e.view.link" target="_blank" rel="noreferrer" class="underline underline-offset-2">{{ e.view.text }}</a>
                            <template v-else>{{ e.view.text }}</template>
                        </p>
                        <p v-if="e.view.detail" class="text-muted-foreground line-clamp-3 break-words whitespace-pre-line">{{ e.view.detail }}</p>
                        <button v-if="e.more" type="button" class="text-muted-foreground hover:text-foreground underline underline-offset-2" :aria-expanded="opened.has(e.id)" @click="toggle(e.id)">{{ opened.has(e.id) ? t('收起') : t('展开') }}</button>
                        <ul v-if="e.more && opened.has(e.id)" class="mt-1 space-y-1">
                            <li v-for="m in e.more" :key="m.id" class="flex gap-3"><time class="text-muted-foreground w-11 shrink-0">{{ clock(m.at) }}</time><span>{{ m.view.text }}<span v-if="m.view.detail" class="text-muted-foreground block">{{ m.view.detail }}</span></span></li>
                        </ul>
                    </div>
                    <GameIcon v-if="e.data.icon" :appid="e.data.icon_appid" :icon="e.data.icon" />
                </li>
            </ol>
        </section>
        <Button v-if="more" variant="outline" class="mt-4 w-full" @click="older">{{ t('加载更早的动态') }}</Button>
    </div>
</template>
