<script setup>
    import { t } from '@/lib/i18n';
    import { ExternalLink } from '@lucide/vue';
    import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
    import { useRouter } from 'vue-router';
    import Feed from '@/components/Feed.vue';
    import Achievements from '@/components/Achievements.vue';
    import Cs2 from '@/components/Cs2.vue';
    import Cs2Teammates from '@/components/Cs2Teammates.vue';
    import ExternalInfo from '@/components/ExternalInfo.vue';
    import GameIcon from '@/components/GameIcon.vue';
    import LoadState from '@/components/LoadState.vue';
    import Look from '@/components/Look.vue';
    import NoteEditor from '@/components/NoteEditor.vue';
    import Person from '@/components/Person.vue';
    import SectionTitle from '@/components/SectionTitle.vue';
    import Timeline from '@/components/Timeline.vue';
    import { Badge } from '@/components/ui/badge';
    import { Button } from '@/components/ui/button';
    import { Skeleton } from '@/components/ui/skeleton';
    import { TabsUnderline } from '@/components/ui/tabs';
    import { api } from '@/lib/api';
    import { clock, dateTime, day, dayLabel, duration, statusColor, statusText, TIERS } from '@/lib/format';
    import { gameColors } from '@/lib/palette';
    import { useStore } from '@/store';

    const { id } = defineProps({ id: { type: String, required: true } });
    const store = useStore();
    const router = useRouter();
    const adding = ref(false);
    const profile = ref(null);
    const error = ref('');
    const days = ref(7);
    const timeline = ref(null);
    const games = ref(null);
    const lists = ref({});
    const tab = ref('events');
    const live = computed(() => store.everyone.find((p) => p.steamid === id));
    const isTarget = computed(() => profile.value?.role === 'target');
    /** 好友的完整资料打开页面才读；已不在名单里的只看留下的记录。 */
    const full = computed(() => isTarget.value || (profile.value?.active && profile.value.visibility === 3));
    const tabs = computed(() => [
        { value: 'events', label: t('动态') }, { value: 'timeline', label: t('时间线') }, { value: 'games', label: t('游戏') },
        { value: 'partners', label: t('和谁玩') }, ...(isTarget.value ? [] : [{ value: 'friends', label: t('好友') }]),
        ...(full.value ? [{ value: 'achievements', label: t('成就') }, ...(profile.value.cs2 ? [{ value: 'cs2', label: 'CS2' }, ...(store.status?.leetify_key ? [{ value: 'teammates', label: t('CS 队友') }] : [])] : []), { value: 'items', label: t('社区') }] : []),
        { value: 'external', label: t('其他网站') }
    ].map((x) => ({ ...x, label: t(x.label) })));

    const colors = computed(() => gameColors(profile.value?.palette));
    const facts = computed(() => {
        const p = profile.value;
        return [
            p.friends_public === 0 ? t('好友列表未公开') : isTarget.value && t('{n} 位好友', { n: p.friends }),
            p.tracked_since && t('从 {time} 开始记录', { time: dateTime(p.tracked_since) }),
            p.aliases.length && t('曾用名：{names}', { names: p.aliases.join(' / ') }),
            p.playtime_public === 0 && t('游戏时长未公开，无法判断隐身游玩')
        ].filter(Boolean).join(' · ');
    });
    const bans = computed(() => {
        const b = profile.value?.bans;
        if (!b) return '';
        return [
            b.NumberOfVACBans && t('{n} 次 VAC 封禁', { n: b.NumberOfVACBans }), b.NumberOfGameBans && t('{n} 次游戏封禁', { n: b.NumberOfGameBans }),
            b.CommunityBanned && t('社区封禁'), b.EconomyBan && b.EconomyBan !== 'none' && t('交易封禁')
        ].filter(Boolean).join(' · ');
    });
    const hiddenClues = ref(false);
    const partners = computed(() => (lists.value.partners ?? []).filter((p) => hiddenClues.value || p.tier !== 'clue'));
    const clueCount = computed(() => (lists.value.partners ?? []).filter((p) => p.tier === 'clue').length);
    const items = (kind) => (lists.value.items ?? []).filter((i) => i.kind === kind);

    const wishes = computed(() => items('wishlist').filter((w) => !w.removed_at));
    const named = computed(() => items('group').filter((g) => g.data.name));
    const none = (kind, text) => {
        if (profile.value.synced[kind]) return text;
        if (['comment', 'review'].includes(kind) && store.status?.community_paused_until) return t('Steam 不让服务器读取这部分，点右边的链接直接看。');
        return isTarget.value || busy.value.items ? t('正在读取，稍后就会出现。') : t('这次没有读到。');
    };

    const showAch = computed(() => isTarget.value || games.value?.some((g) => g.ach_total !== null));
    function achText(g) {
        if (g.ach_total > 0) return `${g.ach_done} / ${g.ach_total}`;
        return { 0: t('无'), [-1]: t('未公开') }[g.ach_total] ?? (g.minutes ? t('待读取') : '');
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
    const failed = ref({});
    async function loadList(name) {
        failed.value = { ...failed.value, [name]: '' };
        try {
            lists.value = { ...lists.value, [name]: await api(`/profiles/${id}/${name}`) };
        } catch (err) {
            failed.value = { ...failed.value, [name]: err.message };
        }
    }
    const busy = ref({});
    let gone = false;
    onUnmounted(() => (gone = true));
    /** 让服务器读好友这一页的内容，读完之前每 4 秒取一次新的。 */
    async function readOnDemand(section) {
        if (isTarget.value || !full.value || busy.value[section]) return;
        busy.value[section] = true;
        try {
            while (!gone) {
                const { busy: more } = await api(`/profiles/${id}/load`, { method: 'POST', body: { section } });
                Object.assign(profile.value, await api(`/profiles/${id}`));
                if (section === 'items') await loadList('items');
                if (!more) break;
                await new Promise((done) => setTimeout(done, 4000));
            }
            if (section === 'achievements') games.value = await api(`/profiles/${id}/games`);
        } catch (err) {
            error.value = err.message;
        } finally {
            busy.value[section] = false;
        }
    }
    watch(tab, (name) => {
        if (['partners', 'friends', 'items'].includes(name) && !lists.value[name]) loadList(name);
        if (['achievements', 'items'].includes(name)) readOnDemand(name);
    });
    onMounted(() => guard(async () => {
        [profile.value, games.value] = await Promise.all([api(`/profiles/${id}`), api(`/profiles/${id}/games`)]);
        readOnDemand('profile');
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
                    <Badge v-if="isTarget" variant="secondary">{{ t('目标') }}</Badge>
                    <Badge v-if="profile.level !== null" variant="outline">{{ t('{n} 级', { n: profile.level }) }}</Badge>
                </h1>
                <p v-if="live" :class="['flex items-center gap-2', statusColor(live)]"><GameIcon v-if="live.game" :appid="live.appid" :icon="live.icon" :name="live.game" size="size-6" />{{ statusText(live, store.now) }}</p>
                <p v-if="bans" class="text-destructive">{{ bans }}</p>
                <p v-if="profile.summary" class="text-muted-foreground mt-1 line-clamp-3 whitespace-pre-line">{{ profile.summary }}</p>
                <p class="text-muted-foreground mt-1">
                    {{ facts }}
                </p>
            </div>
            <Button v-if="!isTarget" variant="outline" size="sm" :disabled="adding" @click="watchHim">{{ t('设为目标') }}</Button>
            <Button v-else-if="store.target?.steamid !== id" variant="outline" size="sm" @click="switchTo">{{ t('切换到这个目标') }}</Button>
            <Button as="a" variant="outline" size="sm" :href="`https://steamcommunity.com/profiles/${id}`" target="_blank" rel="noreferrer"><ExternalLink />{{ t('Steam 主页') }}</Button>
        </header>

        <NoteEditor :profile="profile" @saved="Object.assign(profile, $event)" />
        <TabsUnderline v-model="tab" :items="tabs" :aria-label="t('资料分类')"  unmount-on-hide>
            <template #timeline>
                <div class="my-3 flex gap-2" role="group" :aria-label="t('时间范围')" >
                    <Button v-for="d in [7, 14, 30]" :key="d" size="sm" :variant="days === d ? 'default' : 'outline'" :aria-pressed="days === d" @click="days = d">{{ t('{n} 天', { n: d }) }}</Button>
                </div>
                <Timeline v-if="timeline" :data="timeline" :days="days" :colors="colors" />
                <Skeleton v-else class="h-60 w-full" />
            </template>
            <template #events><Feed :steamid="id" :is-target="isTarget" /></template>
            <template #games>
                <p v-if="!games?.length" class="text-muted-foreground py-6">{{ profile.playtime_public === 0 ? t('对方没有公开游戏时长。') : t('还没有读到游戏。') }}</p>
                <table v-else class="w-full">
                    <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium" colspan="2">{{ t('游戏') }}</th><th class="hidden font-medium sm:table-cell">{{ t('最近游玩') }}</th><th v-if="showAch" class="hidden text-right font-medium sm:table-cell">{{ t('成就') }}</th><th class="text-right font-medium">{{ t('总时长') }}</th></tr></thead>
                    <tbody>
                        <tr v-for="g in games" :key="g.appid" class="border-b last:border-b-0">
                            <td class="w-10 py-2"><GameIcon :appid="g.appid" :icon="g.icon" :name="g.name" /></td>
                            <td class="pr-2"><span class="break-words">{{ g.name ?? g.appid }}</span><span class="text-muted-foreground block text-xs sm:hidden">{{ g.last_played ? dateTime(g.last_played) : '' }}</span></td>
                            <td class="text-muted-foreground hidden sm:table-cell">{{ dateTime(g.last_played) }}</td>
                            <td v-if="showAch" class="hidden text-right sm:table-cell">{{ achText(g) }}</td>
                            <td class="text-right whitespace-nowrap">{{ duration(g.minutes * 60) }}</td>
                        </tr>
                    </tbody>
                </table>
            </template>
            <template #partners>
                <p class="text-muted-foreground my-3">{{ t('最近 30 天的推测。“很可能”是同一房间或服务器；“可能”是玩同一款游戏，且开始或结束时间接近；“线索”只是时间重叠。') }}</p>
                <LoadState v-if="!lists.partners" :error="failed.partners" @retry="loadList('partners')" />
                <p v-else-if="!partners.length" class="py-4">{{ t('还没有发现一起玩的记录。') }}</p>
                <ul v-else class="divide-y">
                    <li v-for="p in partners" :key="p.steamid">
                        <details class="group py-2.5">
                            <summary class="flex cursor-pointer items-center gap-3">
                                <Person :person="p" /><span class="min-w-0 flex-1 truncate font-medium">{{ p.name }}</span>
                                <Badge :variant="p.tier === 'clue' ? 'outline' : 'secondary'">{{ t(TIERS[p.tier]) }}</Badge><span v-if="p.tier !== 'clue'" class="whitespace-nowrap">{{ duration(p.seconds) }}</span>
                            </summary>
                            <ul class="text-muted-foreground mt-2 space-y-1 pl-12">
                                <li v-for="s in p.spans" :key="s.start">{{ dayLabel(s.start) }} {{ clock(s.start) }}–{{ clock(s.end) }} · {{ s.game }} · {{ t(TIERS[s.tier]) }}</li>
                            </ul>
                        </details>
                    </li>
                </ul>
                <Button v-if="clueCount" variant="ghost" size="sm" class="mt-2" @click="hiddenClues = !hiddenClues">{{ hiddenClues ? t('收起线索') : t('显示 {n} 条线索', { n: clueCount }) }}</Button>
            </template>
            <template #friends>
                <LoadState v-if="!lists.friends" :error="failed.friends" @retry="loadList('friends')" />
                <p v-if="lists.friends && !lists.friends.length" class="text-muted-foreground py-6">{{ profile.friends_public === 0 ? t('好友列表未公开。') : t('没有读到好友。') }}</p>
                <p v-if="!isTarget" class="text-muted-foreground my-3">{{ t('只显示监控名单内的好友。') }}</p>
                <table v-if="lists.friends?.length" class="w-full">
                    <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium">{{ t('好友') }}</th><th class="font-medium">{{ t('成为好友') }}</th><th class="text-right font-medium">{{ t('共同好友') }}</th></tr></thead>
                    <tbody>
                        <tr v-for="f in lists.friends" :key="f.steamid" class="border-b last:border-b-0">
                            <td class="py-2"><RouterLink :to="`/u/${f.steamid}`" class="flex items-center gap-3 hover:underline"><Person :person="f" size="size-8" /><span class="break-all">{{ f.name ?? f.steamid }}</span><Badge v-if="f.removed_at" variant="outline">{{ t('已不是好友') }}</Badge></RouterLink></td>
                            <td class="text-muted-foreground">{{ f.since ? day(f.since) : t('未知') }}</td>
                            <td class="text-right">{{ f.friends_public ? f.mutual : f.friends_public === 0 ? t('未公开') : t('读取中') }}</td>
                        </tr>
                    </tbody>
                </table>
            </template>
            <template #achievements><Achievements :steamid="id" :count="profile.achievements" :busy="busy.achievements" /></template>
            <template #cs2><Cs2 :steamid="id" /></template>
            <template #teammates><Cs2Teammates :steamid="id" /></template>
            <template #items>
                <LoadState v-if="!lists.items" :error="failed.items" @retry="loadList('items')" />
                <div v-else class="mt-3 space-y-8">
                    <section>
                        <SectionTitle :href="`https://steamcommunity.com/profiles/${id}/allcomments`">{{ t('主页留言') }} {{ profile.synced.comment ? items('comment').length : '' }}</SectionTitle>
                        <p v-if="!items('comment').length" class="text-muted-foreground">{{ none('comment', t('没有留言。')) }}</p>
                        <ul class="divide-y">
                            <li v-for="c in items('comment')" :key="c.id" class="py-2.5">
                                <p><a :href="`https://steamcommunity.com/profiles/${c.data.author_id}`" target="_blank" rel="noreferrer" class="font-medium hover:underline">{{ c.data.author }}</a><time class="text-muted-foreground ml-2">{{ dateTime(c.at) }}</time><Badge v-if="c.removed_at" variant="outline" class="ml-2">{{ t('已消失') }}</Badge></p>
                                <p class="break-words whitespace-pre-line">{{ c.data.text }}</p>
                            </li>
                        </ul>
                    </section>
                    <section>
                        <SectionTitle :href="`https://store.steampowered.com/wishlist/profiles/${id}/`">{{ t('愿望单') }} {{ wishes.length || '' }}</SectionTitle>
                        <p v-if="!wishes.length" class="text-muted-foreground">{{ busy.items && !profile.synced.wishlist ? t('正在读取，稍后就会出现。') : t('愿望单是空的，或者没有公开。') }}</p>
                        <ul class="grid gap-x-6 sm:grid-cols-2">
                            <li v-for="w in wishes" :key="w.id" class="flex items-center gap-3 border-b py-2">
                                <GameIcon :appid="w.data.appid" :icon="w.data.icon" :name="w.data.game" /><span class="min-w-0 flex-1 break-words">{{ w.data.game ?? w.data.appid }}</span><span class="text-muted-foreground">{{ w.at ? day(w.at) : '' }}</span>
                            </li>
                        </ul>
                    </section>
                    <section v-if="profile.look">
                        <SectionTitle :href="`https://steamcommunity.com/profiles/${id}`">{{ t('主页装扮') }}</SectionTitle>
                        <Look :look="profile.look" />
                    </section>
                    <section>
                        <SectionTitle :href="`https://steamcommunity.com/profiles/${id}/screenshots/`">{{ t('截图') }} {{ profile.synced.screenshot ? items('screenshot').length : '' }}</SectionTitle>
                        <p v-if="!items('screenshot').length" class="text-muted-foreground">{{ none('screenshot', t('没有公开截图。')) }}</p>
                        <ul class="grid grid-cols-2 gap-3 sm:grid-cols-3">
                            <li v-for="s in items('screenshot')" :key="s.id">
                                <a :href="`https://steamcommunity.com/sharedfiles/filedetails/?id=${s.id}`" target="_blank" rel="noreferrer"><img v-if="s.data.image" :src="`${s.data.image}?imw=512&ima=fit`" :alt="s.data.title || s.data.game || t('截图')" loading="lazy" class="bg-muted aspect-video w-full rounded object-cover" /><span class="text-muted-foreground mt-1 block truncate">{{ [s.removed_at && t('已消失'), s.data.title || s.data.game].filter(Boolean).join(' · ') }}</span></a>
                            </li>
                        </ul>
                    </section>
                    <section v-for="[kind, title] in [['artwork', '作品'], ['guide', '指南']].filter(([k]) => items(k).length)" :key="kind">
                        <h2 class="mb-2 font-semibold">{{ t(title) }} {{ items(kind).length }}</h2>
                        <ul class="grid grid-cols-2 gap-3 sm:grid-cols-3">
                            <li v-for="s in items(kind)" :key="s.id"><a :href="`https://steamcommunity.com/sharedfiles/filedetails/?id=${s.id}`" target="_blank" rel="noreferrer"><img v-if="s.data.image" :src="s.data.image" alt="" loading="lazy" class="bg-muted aspect-video w-full rounded object-cover" /><span class="mt-1 block truncate">{{ [s.removed_at && t('已消失'), s.data.title].filter(Boolean).join(' · ') }}</span></a></li>
                        </ul>
                    </section>
                    <section>
                        <SectionTitle :href="`https://steamcommunity.com/profiles/${id}/recommended/`">{{ t('评测') }} {{ profile.synced.review ? items('review').length : '' }}</SectionTitle>
                        <p v-if="!items('review').length" class="text-muted-foreground">{{ none('review', t('没有写过评测。')) }}</p>
                        <ul class="divide-y"><li v-for="r in items('review')" :key="r.id" class="py-2.5"><p class="font-medium">{{ r.data.recommended ? t('推荐') : t('不推荐') }} {{ r.data.game ?? r.data.appid }}<Badge v-if="r.removed_at" variant="outline" class="ml-2">{{ t('已消失') }}</Badge></p><p class="break-words whitespace-pre-line">{{ r.data.text }}</p></li></ul>
                    </section>
                    <section>
                        <SectionTitle :href="`https://steamcommunity.com/profiles/${id}/groups/`">{{ t('群组') }} {{ profile.synced.group ? items('group').length : '' }}</SectionTitle>
                        <p v-if="!named.length" class="text-muted-foreground">{{ profile.synced.group && !items('group').length ? t('没有公开群组。') : store.status?.community_paused_until ? t('Steam 不让服务器读取群组名称，点右边的链接直接看。') : isTarget || busy.items ? t('正在读取，稍后就会出现。') : t('这次没有读到。') }}</p>
                        <ul class="grid gap-x-6 sm:grid-cols-2">
                            <li v-for="g in named" :key="g.id" class="flex items-center gap-3 border-b py-2">
                                <Person :person="{ name: g.data.name, avatar: g.data.avatar }" size="size-8" /><a :href="`https://steamcommunity.com/groups/${encodeURIComponent(g.data.url)}`" target="_blank" rel="noreferrer" class="min-w-0 break-words hover:underline">{{ g.data.name }}</a>
                                <Badge v-if="g.removed_at" variant="outline">{{ t('已离开') }}</Badge>
                            </li>
                        </ul>
                    </section>
                </div>
            </template>
            <template #external><ExternalInfo :steamid="id" /></template>
        </TabsUnderline>
    </template>
</template>
