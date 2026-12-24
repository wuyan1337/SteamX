<script setup>
    import { computed, ref, useTemplateRef, watch } from 'vue';
    import { Button } from '@/components/ui/button';
    import { api } from '@/lib/api';
    import { dateTime } from '@/lib/format';
    import GameIcon from './GameIcon.vue';
    import LoadState from './LoadState.vue';

    const props = defineProps({ steamid: { type: String, required: true }, count: { type: Number, default: 0 }, busy: Boolean });
    const PAGE = 200;
    const page = ref(1);
    const data = ref(null);
    const error = ref('');
    const loading = ref(false);
    const top = useTemplateRef('top');
    const pages = computed(() => Math.max(1, Math.ceil((data.value?.total ?? 0) / PAGE)));

    async function load() {
        const mine = page.value;
        loading.value = true;
        error.value = '';
        try {
            const got = await api(`/profiles/${props.steamid}/achievements?page=${mine}`);
            if (mine === page.value) data.value = got;
        } catch (err) {
            if (mine === page.value) [data.value, error.value] = [null, err.message];
        } finally {
            if (mine === page.value) loading.value = false;
        }
    }
    function go(n) {
        page.value = n;
        top.value?.scrollIntoView({ block: 'start' });
    }
    watch(page, load, { immediate: true });
    watch(() => props.count, load); // 好友的成就边读边出现
</script>

<template>
    <div ref="top" class="scroll-mt-4">
        <LoadState v-if="!data" :error="error" @retry="load" />
        <p v-else-if="!data.total" class="text-muted-foreground py-6">{{ busy ? t('正在读取，稍后就会出现。') : t('还没有读到成就。') }}</p>
        <template v-else>
            <p class="text-muted-foreground my-3">{{ pages > 1 ? t('共 {n} 个，第 {a}–{b} 个', { n: data.total, a: (page - 1) * PAGE + 1, b: Math.min(page * PAGE, data.total) }) : t('共 {n} 个', { n: data.total }) }}<span v-if="busy" class="ml-2">{{ t('还在读取') }}</span></p>
            <ul :class="['divide-y transition-opacity', loading ? 'opacity-50' : '']">
                <li v-for="a in data.items" :key="`${a.appid}-${a.api}`" class="flex items-center gap-3 py-2.5">
                    <GameIcon :appid="a.appid" :icon="a.icon" :name="a.game" />
                    <span class="min-w-0 flex-1"><span class="block font-medium">{{ a.name }}</span><span class="text-muted-foreground block">{{ [a.game, a.description].filter(Boolean).join(' · ') }}</span></span>
                    <time class="text-muted-foreground text-right text-xs">{{ dateTime(a.unlocked_at) }}</time>
                </li>
            </ul>
            <nav v-if="pages > 1" class="mt-4 flex flex-wrap justify-center gap-2" :aria-label="t('分页')">
                <Button variant="outline" size="sm" :disabled="page === 1" @click="go(page - 1)">{{ t('上一页') }}</Button>
                <template v-for="n in pages" :key="n">
                    <Button v-if="n === 1 || n === pages || Math.abs(n - page) < 3" size="sm" :variant="n === page ? 'default' : 'outline'" :aria-current="n === page ? 'page' : undefined" @click="go(n)">{{ n }}</Button>
                    <span v-else-if="Math.abs(n - page) === 3" class="self-center">…</span>
                </template>
                <Button variant="outline" size="sm" :disabled="page === pages" @click="go(page + 1)">{{ t('下一页') }}</Button>
            </nav>
        </template>
    </div>
</template>
