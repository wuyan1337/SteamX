<script setup>
    import { t } from '@/lib/i18n';
    import { ChartColumn, House, Settings, TriangleAlert, Users } from '@lucide/vue';
    import { computed, onMounted, onUnmounted, watch } from 'vue';
    import { useRoute, useRouter } from 'vue-router';
    import FriendsBar from '@/components/FriendsBar.vue';
    import TargetSwitcher from '@/components/TargetSwitcher.vue';
    import { Toaster } from '@/components/ui/sonner';
    import { ago } from '@/lib/format';
    import { useStore } from '@/store';

    const store = useStore();
    const route = useRoute();
    const router = useRouter();
    const NAV = [['/', '主页', House], ['/people', '好友', Users], ['/stats', '统计', ChartColumn], ['/settings', '设置', Settings]];

    /** 只有采集真的有问题时才提示。 */
    const problem = computed(() => {
        const s = store.status;
        if (store.error) return store.error;
        if (!s) return '';
        if (s.error) return t('采集出错：{e}', { e: s.error });
        if (s.paused_until) return t('Steam 限制了请求，采集暂停中，稍后自动恢复');
        if (s.last_poll && s.now - s.last_poll > 300) return t('采集停了，最后一次是{time}', { time: ago(s.last_poll) });
        if (s.library_limited) return s.recent_limited ? t('Steam 限制了游戏时长的读取，隐身判断会晚一些') : t('Steam 限制了游戏库的读取，好友的隐身判断会晚一些');
        if (s.calls >= s.soft_limit) return t('今天的 Steam 请求快用完了，好友更新已放慢');
        return '';
    });

    watch(() => store.user, (ok) => ok && store.refresh(), { immediate: true });
    // 没有 Key 或目标时先走引导，完成后自动进首页
    watch(() => [store.needsSetup, store.loaded, route.name], () => {
        if (!store.user || !store.loaded || route.name === 'login') return;
        if (store.needsSetup && !['setup', 'settings'].includes(route.name)) router.replace('/setup');
        else if (!store.needsSetup && route.name === 'setup') router.replace('/');
    });
    // 当前目标只有一个页面，就是主页
    watch(() => [route.params.id, store.target?.steamid], ([id, target]) => {
        if (route.name === 'profile' && id === target) router.replace('/');
    });
    let timer;
    onMounted(() => (timer = setInterval(() => document.hidden || store.refresh(), 30000)));
    onUnmounted(() => clearInterval(timer));
</script>

<template>
    <RouterView v-if="['login', 'setup'].includes(route.name) || !store.user" />
    <div v-else class="flex min-h-dvh">
        <nav :aria-label="t('主导航')"  class="bg-sidebar fixed inset-x-0 bottom-0 z-20 flex border-t pb-[env(safe-area-inset-bottom)] md:sticky md:top-0 md:h-dvh md:w-56 md:shrink-0 md:flex-col md:gap-1 md:border-t-0 md:border-r md:p-3">
            <span class="hidden items-center gap-2 px-2 pt-1 pb-4 text-lg font-semibold md:flex"><img src="/favicon.svg" alt="" class="size-6" />SteamX</span>
            <TargetSwitcher class="mb-3 hidden md:block" />
            <RouterLink
                v-for="[to, text, icon] in NAV"
               :key="to"
               :to="to"
                class="text-muted-foreground hover:bg-sidebar-accent flex flex-1 flex-col items-center gap-1 rounded-md py-2 md:flex-none md:flex-row md:gap-3 md:px-2"
                exact-active-class="text-sidebar-foreground! font-semibold md:bg-sidebar-accent">
                <component :is="icon" class="size-5" aria-hidden="true" />{{ t(text) }}
            </RouterLink>
        </nav>
        <main class="min-w-0 flex-1 px-4 pt-4 pb-24 md:px-6 md:pb-8">
            <div class="mx-auto max-w-4xl">
                <TargetSwitcher class="mb-4 md:hidden" />
                <p v-if="problem" role="alert" class="text-warn mb-4 flex items-center gap-2 rounded-md border border-current px-3 py-2">
                    <TriangleAlert class="size-4 shrink-0" aria-hidden="true" />{{ problem }}
                </p>
                <RouterView :key="route.name === 'profile' ? route.params.id : route.name === 'settings' ? 'settings' : `${route.name}-${store.target?.steamid}`" />
            </div>
        </main>
        <aside :aria-label="t('好友状态')"  class="bg-sidebar sticky top-0 hidden h-dvh w-72 shrink-0 border-l lg:block"><FriendsBar /></aside>
    </div>
    <Toaster position="top-center" />
</template>
