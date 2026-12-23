<script setup>
    import { ExternalLink } from '@lucide/vue';
    import { computed, onMounted, ref, watch } from 'vue';
    import { useRoute, useRouter } from 'vue-router';
    import EventList from '@/components/EventList.vue';
    import GameIcon from '@/components/GameIcon.vue';
    import Person from '@/components/Person.vue';
    import Timeline from '@/components/Timeline.vue';
    import { Badge } from '@/components/ui/badge';
    import { Button } from '@/components/ui/button';
    import { Skeleton } from '@/components/ui/skeleton';
    import { TabsUnderline } from '@/components/ui/tabs';
    import { api } from '@/lib/api';
    import { clock, dateTime, dayLabel, duration, statusColor, statusText, TIERS } from '@/lib/format';
    import { useStore } from '@/store';

    const id = useRoute().params.id;
    const store = useStore();
    const router = useRouter();
    const adding = ref(false);
    const profile = ref(null);
    const error = ref('');
    const days = ref(7);
    const timeline = ref(null);
    const games = ref(null);
    const lists = ref({});
    const tab = ref('timeline');
    const live = computed(() => store.everyone.find((p) => p.steamid === id));
    const isTarget = computed(() => profile.value?.role === 'target');
    const tabs = computed(() => [
        { value: 'timeline', label: '时间线' }, { value: 'events', label: '动态' }, { value: 'games', label: '游戏' },
        { value: 'partners', label: '和谁玩' }, { value: 'friends', label: '好友' },
        ...(isTarget.value ? [{ value: 'achievements', label: '成就' }, { value: 'items', label: '社区' }] : [])
    ]);

    /** 颜色跟着游戏走：最近玩过的 7 个按 appid 固定分配，切换时间范围不变色。 */
    const colors = computed(() => {
        const recent = (games.value ?? []).filter((g) => g.last_played).slice(0, 7).map((g) => g.appid).sort((a, b) => a - b);
        return Object.fromEntries(recent.map((appid, i) => [String(appid), `var(--series-${i + 1})`]));
    });
    const facts = computed(() => {
        const p = profile.value;
        return [
            p.friends_public === 0 ? '好友列表未公开' : isTarget.value && `${p.friends} 位好友`,
            p.tracked_since && `从 ${dateTime(p.tracked_since)} 开始记录`,
            p.playtime_public === 0 && '游戏时长未公开，无法判断隐身游玩'
        ].filter(Boolean).join(' · ');
    });
    const bans = computed(() => {
        const b = profile.value?.bans;
        if (!b) return '';
        return [
            b.NumberOfVACBans && `${b.NumberOfVACBans} 次 VAC 封禁`, b.NumberOfGameBans && `${b.NumberOfGameBans} 次游戏封禁`,
            b.CommunityBanned && '社区封禁', b.EconomyBan && b.EconomyBan !== 'none' && '交易封禁'
        ].filter(Boolean).join('，');
    });
    const hiddenClues = ref(false);
    const partners = computed(() => (lists.value.partners ?? []).filter((p) => hiddenClues.value || p.tier !== 'clue'));
    const clueCount = computed(() => (lists.value.partners ?? []).filter((p) => p.tier === 'clue').length);
    const items = (kind) => (lists.value.items ?? []).filter((i) => i.kind === kind);

    const none = (kind, text) => (profile.value.synced[kind] ? text : '还没有读到，等待 Steam 社区页面更新。');

    function achText(g) {
        if (g.ach_total > 0) return `${g.ach_done} / ${g.ach_total}`;
        return { 0: '无', [-1]: '未公开' }[g.ach_total] ?? (g.minutes ? '待读取' : '');
    }

    async function guard(fn) {
        try {
            await fn();
            error.value = '';
        } catch (err) {
            error.value = err.message;
        }
    }
    const switchTo = () => {
        store.choose(id);
        router.push('/');
    };
    const watchHim = () => guard(async () => {
        adding.value = true;
        await store.addTarget(id).finally(() => (adding.value = false));
        router.push('/');
    });
    const loadTimeline = () => guard(async () => (timeline.value = await api(`/profiles/${id}/timeline?days=${days.value}`)));
    watch(days, loadTimeline);
    watch(tab, (t) => {
        if (['partners', 'friends', 'achievements', 'items'].includes(t) && !lists.value[t]) {
            guard(async () => (lists.value = { ...lists.value, [t]: await api(`/profiles/${id}/${t}`) }));
        }
    });
    onMounted(() => guard(async () => {
        [profile.value, games.value] = await Promise.all([api(`/profiles/${id}`), api(`/profiles/${id}/games`)]);
        await loadTimeline();
    }));
</script>

<template>
    <p v-if="error" role="alert" class="text-destructive mb-4">{{ error }}</p>
    <Skeleton v-if="!profile && !error" class="h-24 w-full" />
    <template v-if="profile">
        <header class="mb-4 flex flex-wrap items-start gap-x-4 gap-y-3">
            <Person :person="{ ...profile, status: live?.status }" size="size-16" />
            <div class="min-w-[min(100%-5rem,15rem)] flex-1">
                <h1 class="flex flex-wrap items-center gap-2 text-xl font-semibold">
                    <span class="break-all">{{ profile.name ?? id }}</span>
                    <Badge v-if="isTarget" variant="secondary">目标</Badge>
                    <Badge v-if="profile.level !== null" variant="outline">{{ profile.level }} 级</Badge>
                </h1>
                <p v-if="live" :class="statusColor(live)">{{ statusText(live, store.now) }}</p>
                <p v-if="bans" class="text-destructive">{{ bans }}</p>
                <p v-if="profile.summary" class="text-muted-foreground mt-1 line-clamp-3 whitespace-pre-line">{{ profile.summary }}</p>
                <p class="text-muted-foreground mt-1">
                    {{ facts }}
                </p>
            </div>
            <Button v-if="!isTarget" variant="outline" size="sm" :disabled="adding" @click="watchHim">设为目标</Button>
            <Button v-else-if="store.target?.steamid !== id" variant="outline" size="sm" @click="switchTo">切换到他</Button>
            <Button as="a" variant="outline" size="sm" :href="`https://steamcommunity.com/profiles/${id}`" target="_blank" rel="noreferrer"><ExternalLink />Steam 主页</Button>
        </header>

        <TabsUnderline v-model="tab" :items="tabs" aria-label="资料分类" unmount-on-hide>
            <template #timeline>
                <div class="my-3 flex gap-2" role="group" aria-label="时间范围">
                    <Button v-for="d in [7, 14, 30]" :key="d" size="sm" :variant="days === d ? 'default' : 'outline'" :aria-pressed="days === d" @click="days = d">{{ d }} 天</Button>
                </div>
                <Timeline v-if="timeline" :data="timeline" :days="days" :colors="colors" />
                <Skeleton v-else class="h-60 w-full" />
            </template>
            <template #events><EventList :steamid="id" /></template>
            <template #games>
                <p v-if="!games?.length" class="text-muted-foreground py-6">{{ profile.playtime_public === 0 ? '对方没有公开游戏时长。' : '还没有读到游戏。' }}</p>
                <table v-else class="w-full">
                    <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium" colspan="2">游戏</th><th class="hidden font-medium sm:table-cell">最近游玩</th><th v-if="isTarget" class="hidden text-right font-medium sm:table-cell">成就</th><th class="text-right font-medium">监控以来</th><th class="text-right font-medium">总时长</th></tr></thead>
                    <tbody>
                        <tr v-for="g in games" :key="g.appid" class="border-b last:border-b-0">
                            <td class="w-10 py-2"><GameIcon :appid="g.appid" :icon="g.icon" /></td>
                            <td class="pr-2"><span class="break-words">{{ g.name ?? g.appid }}</span><span class="text-muted-foreground block text-xs sm:hidden">{{ g.last_played ? dateTime(g.last_played) : '' }}</span></td>
                            <td class="text-muted-foreground hidden sm:table-cell">{{ dateTime(g.last_played) }}</td>
                            <td v-if="isTarget" class="hidden text-right sm:table-cell">{{ achText(g) }}</td>
                            <td class="text-right whitespace-nowrap">{{ g.gained > 0 ? `+${duration(g.gained * 60)}` : '没变' }}</td>
                            <td class="text-right whitespace-nowrap">{{ duration(g.minutes * 60) }}</td>
                        </tr>
                    </tbody>
                </table>
            </template>
            <template #partners>
                <p class="text-muted-foreground my-3">最近 30 天的推测。“很可能”是同一房间或服务器；“可能”是玩同一款游戏，且开始或结束时间接近；“线索”只是时间重叠。</p>
                <Skeleton v-if="!lists.partners" class="h-32 w-full" />
                <p v-else-if="!partners.length" class="py-4">还没有发现一起玩的记录。</p>
                <ul v-else class="divide-y">
                    <li v-for="p in partners" :key="p.steamid">
                        <details class="group py-2.5">
                            <summary class="flex cursor-pointer items-center gap-3">
                                <Person :person="p" /><span class="min-w-0 flex-1 truncate font-medium">{{ p.name }}</span>
                                <Badge :variant="p.tier === 'clue' ? 'outline' : 'secondary'">{{ TIERS[p.tier] }}</Badge><span class="whitespace-nowrap">{{ duration(p.seconds) }}</span>
                            </summary>
                            <ul class="text-muted-foreground mt-2 space-y-1 pl-12">
                                <li v-for="s in p.spans" :key="s.start">{{ dayLabel(s.start) }} {{ clock(s.start) }}–{{ clock(s.end) }} · {{ s.game }} · {{ TIERS[s.tier] }}</li>
                            </ul>
                        </details>
                    </li>
                </ul>
                <Button v-if="clueCount" variant="ghost" size="sm" class="mt-2" @click="hiddenClues = !hiddenClues">{{ hiddenClues ? '收起线索' : `显示 ${clueCount} 条线索` }}</Button>
            </template>
            <template #friends>
                <p v-if="lists.friends && !lists.friends.length" class="text-muted-foreground py-6">{{ profile.friends_public === 0 ? '好友列表未公开。' : '没有读到好友。' }}</p>
                <p v-if="!isTarget" class="text-muted-foreground my-3">只显示监控名单内的好友。</p>
                <table v-if="lists.friends?.length" class="w-full">
                    <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium">好友</th><th class="font-medium">成为好友</th><th class="text-right font-medium">共同好友</th></tr></thead>
                    <tbody>
                        <tr v-for="f in lists.friends" :key="f.steamid" class="border-b last:border-b-0">
                            <td class="py-2"><RouterLink :to="`/u/${f.steamid}`" class="flex items-center gap-3 hover:underline"><Person :person="f" size="size-8" /><span class="break-all">{{ f.name ?? f.steamid }}</span><Badge v-if="f.removed_at" variant="outline">已不是好友</Badge></RouterLink></td>
                            <td class="text-muted-foreground">{{ f.since ? dateTime(f.since).split(' ')[0] : '未知' }}</td>
                            <td class="text-right">{{ f.friends_public ? f.mutual : f.friends_public === 0 ? '未公开' : '读取中' }}</td>
                        </tr>
                    </tbody>
                </table>
            </template>
            <template #achievements>
                <p v-if="lists.achievements && !lists.achievements.length" class="text-muted-foreground py-6">还没有读到成就。</p>
                <p v-else class="text-muted-foreground my-3">共 {{ profile.achievements }} 个{{ profile.achievements > 200 ? '，显示最近 200 个' : '' }}。</p>
                <ul class="divide-y">
                    <li v-for="a in lists.achievements" :key="a.appid + a.name + a.unlocked_at" class="flex items-center gap-3 py-2.5">
                        <GameIcon :appid="a.appid" :icon="a.icon" />
                        <span class="min-w-0 flex-1"><span class="block font-medium">{{ a.name }}</span><span class="text-muted-foreground block">{{ [a.game, a.description].filter(Boolean).join(' · ') }}</span></span>
                        <time class="text-muted-foreground text-right text-xs">{{ dateTime(a.unlocked_at) }}</time>
                    </li>
                </ul>
            </template>
            <template #items>
                <Skeleton v-if="!lists.items" class="mt-3 h-32 w-full" />
                <div v-else class="mt-3 space-y-8">
                    <section>
                        <h2 class="mb-1 font-semibold">主页留言 {{ profile.synced.comment ? items('comment').length : '' }}</h2>
                        <p v-if="!items('comment').length" class="text-muted-foreground">{{ none('comment', '没有留言。') }}</p>
                        <ul class="divide-y">
                            <li v-for="c in items('comment')" :key="c.id" class="py-2.5">
                                <p><a :href="`https://steamcommunity.com/profiles/${c.data.author_id}`" target="_blank" rel="noreferrer" class="font-medium hover:underline">{{ c.data.author }}</a><time class="text-muted-foreground ml-2">{{ dateTime(c.at) }}</time><Badge v-if="c.removed_at" variant="outline" class="ml-2">已消失</Badge></p>
                                <p class="break-words whitespace-pre-line">{{ c.data.text }}</p>
                            </li>
                        </ul>
                    </section>
                    <section>
                        <h2 class="mb-2 font-semibold">截图 {{ profile.synced.screenshot ? items('screenshot').length : '' }}</h2>
                        <p v-if="!items('screenshot').length" class="text-muted-foreground">{{ none('screenshot', '没有公开截图。') }}</p>
                        <ul class="grid grid-cols-2 gap-3 sm:grid-cols-3">
                            <li v-for="s in items('screenshot')" :key="s.id">
                                <a :href="`https://steamcommunity.com/sharedfiles/filedetails/?id=${s.id}`" target="_blank" rel="noreferrer"><img v-if="s.data.image" :src="`${s.data.image}?imw=512&ima=fit`" :alt="s.data.title || `${s.data.game ?? ''} 截图`" loading="lazy" class="bg-muted aspect-video w-full rounded object-cover" /><span class="text-muted-foreground mt-1 block truncate">{{ s.removed_at ? '已消失 · ' : '' }}{{ s.data.title || s.data.game }}</span></a>
                            </li>
                        </ul>
                    </section>
                    <section>
                        <h2 class="mb-1 font-semibold">评测 {{ profile.synced.review ? items('review').length : '' }}</h2>
                        <p v-if="!items('review').length" class="text-muted-foreground">{{ none('review', '没有写过评测。') }}</p>
                        <ul class="divide-y"><li v-for="r in items('review')" :key="r.id" class="py-2.5"><p class="font-medium">{{ r.data.recommended ? '推荐' : '不推荐' }} {{ r.data.game ?? r.data.appid }}<Badge v-if="r.removed_at" variant="outline" class="ml-2">已消失</Badge></p><p class="break-words whitespace-pre-line">{{ r.data.text }}</p></li></ul>
                    </section>
                    <section>
                        <h2 class="mb-1 font-semibold">群组 {{ profile.synced.group ? items('group').length : '' }}</h2>
                        <ul class="grid gap-x-6 sm:grid-cols-2">
                            <li v-for="g in items('group')" :key="g.id" class="flex items-center gap-3 border-b py-2">
                                <Person :person="{ name: g.data.name ?? '…', avatar: g.data.avatar }" size="size-8" /><a v-if="g.data.url" :href="`https://steamcommunity.com/groups/${encodeURIComponent(g.data.url)}`" target="_blank" rel="noreferrer" class="min-w-0 break-words hover:underline">{{ g.data.name }}</a><span v-else class="text-muted-foreground">{{ g.data.name ?? '名称获取中' }}</span>
                                <Badge v-if="g.removed_at" variant="outline">已离开</Badge>
                            </li>
                        </ul>
                    </section>
                </div>
            </template>
        </TabsUnderline>
    </template>
</template>
