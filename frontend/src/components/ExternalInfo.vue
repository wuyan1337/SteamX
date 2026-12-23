<script setup>
    import { ExternalLink } from '@lucide/vue';
    import { onMounted, ref } from 'vue';
    import { Skeleton } from '@/components/ui/skeleton';
    import { api } from '@/lib/api';
    import { ago } from '@/lib/format';
    import { t } from '@/lib/i18n';

    const props = defineProps({ steamid: { type: String, required: true } });
    const sources = ref([]);
    const NAMES = { faceit: 'FACEIT', leetify: 'Leetify', steamladder: 'SteamLadder' };
    const LINKS = [
        ['CSRep', `https://csrep.gg/player/${props.steamid}`], ['CSStats', `https://csstats.gg/player/${props.steamid}`],
        ['SteamID.uk', `https://steamid.uk/profile/${props.steamid}`], ['SteamRep', `https://steamrep.com/profiles/${props.steamid}`],
        ['SteamDB', `https://steamdb.info/calculator/${props.steamid}/`], ['FACEIT Finder', `https://faceitfinder.com/profile/${props.steamid}`],
        ['Leetify', `https://leetify.com/app/profile/${props.steamid}`], ['SteamLadder', `https://steamladder.com/profile/${props.steamid}/`]
    ];

    /** 数值按来源原样展示，不换算、不合成总分。 */
    function facts(key, d) {
        const rows = {
            faceit: () => [['等级', d.skill_level], ['ELO', d.faceit_elo], ['昵称', d.nickname], ['场次', d.stats['Matches']], ['胜率', d.stats['Win Rate %'] && `${d.stats['Win Rate %']}%`], ['平均 K/D', d.stats['Average K/D Ratio']], ['爆头率', d.stats['Average Headshots %'] && `${d.stats['Average Headshots %']}%`]],
            leetify: () => [['Premier 分数', d.ranks.premier], ['Aim', d.rating.aim], ['Positioning', d.rating.positioning], ['Utility', d.rating.utility], ['场次', d.total_matches]],
            steamladder: () => [['等级排名（全球）', d.rank.worldwide_xp], ['等级排名（地区）', d.rank.region_xp], ['等级排名（国家）', d.rank.country_xp], ['游戏数排名（全球）', d.rank.worldwide_games], ['时长排名（全球）', d.rank.worldwide_playtime]]
        }[key]();
        return rows.filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => [k, typeof v === 'number' ? v.toLocaleString() : v]);
    }

    onMounted(async () => {
        const enabled = await api('/external').catch(() => ({}));
        sources.value = Object.keys(NAMES).filter((k) => enabled[k]).map((key) => ({ key, data: null, error: '' }));
        for (const s of sources.value) {
            api(`/profiles/${props.steamid}/external/${s.key}`).then((d) => (s.data = d), (err) => (s.error = err.message));
        }
    });
</script>

<template>
    <div class="mt-4 space-y-8">
        <section v-for="s in sources" :key="s.key">
            <h2 class="mb-2 font-semibold">{{ NAMES[s.key] }}</h2>
            <p v-if="s.error" class="text-destructive">{{ s.error }}</p>
            <Skeleton v-else-if="!s.data" class="h-16 w-full" />
            <p v-else-if="!s.data.found" class="text-muted-foreground">{{ t('这里没有这个账号的资料。') }}</p>
            <template v-else>
                <dl class="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
                    <div v-for="[k, v] in facts(s.key, s.data)" :key="k"><dt class="text-muted-foreground">{{ t(k) }}</dt><dd class="text-base font-semibold break-all">{{ v }}</dd></div>
                </dl>
                <p class="text-muted-foreground mt-3">
                    <a v-if="s.key === 'leetify'" href="https://leetify.com/" target="_blank" rel="noreferrer" class="underline underline-offset-2">Data Provided by Leetify</a><template v-else>{{ t('数据来自 {name}', { name: NAMES[s.key] }) }}</template> · {{ t('{time}获取', { time: ago(s.data.fetched_at) }) }}
                </p>
            </template>
        </section>
        <section>
            <h2 class="mb-2 font-semibold">{{ t('到其他网站查看') }}</h2>
            <ul class="flex flex-wrap gap-2">
                <li v-for="[name, url] in LINKS" :key="name"><a :href="url" target="_blank" rel="noreferrer" class="hover:bg-accent flex items-center gap-1.5 rounded-md border px-3 py-1.5">{{ name === 'Leetify' ? 'View on Leetify' : name }}<ExternalLink class="text-muted-foreground size-3.5" aria-hidden="true" /></a></li>
            </ul>
            <p v-if="sources.length < 3" class="text-muted-foreground mt-3">{{ t('在“设置”里填上 FACEIT、Leetify、SteamLadder 的 Key，就能直接在这里看到数据。') }}</p>
        </section>
    </div>
</template>
