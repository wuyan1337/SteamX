<script setup>
    import { ref } from 'vue';
    import { useRoute, useRouter } from 'vue-router';
    import { toast } from 'vue-sonner';
    import AddTarget from '@/components/AddTarget.vue';
    import ChangePassword from '@/components/ChangePassword.vue';
    import LeetifyKey from '@/components/LeetifyKey.vue';
    import SteamKey from '@/components/SteamKey.vue';
    import DataSettings from '@/components/DataSettings.vue';
    import Person from '@/components/Person.vue';
    import { Button } from '@/components/ui/button';
    import { api } from '@/lib/api';
    import { ago, clock } from '@/lib/format';
    import { lang, setLang, t } from '@/lib/i18n';
    import { applyTheme, theme } from '@/lib/theme';
    import { useStore } from '@/store';

    const store = useStore();
    const router = useRouter();
    const adding = useRoute().query.add === '1';
    const editingKey = ref(false);
    const editingLeetify = ref(false);
    const removing = ref('');
    const JOBS = { cs2: 'CS2 战绩', wishlist: '愿望单', look: '主页装扮',
        library: '游戏时长', friends: '好友列表', bans: '封禁', achievements: '成就', badges: '等级徽章', groups: '群组',
        details: '个人简介', comments: '评论', screenshots: '截图', reviews: '评测', group_names: '群组名称', aliases: '曾用名', artworks: '作品', guides: '指南'
    };

    async function run(fn, ok) {
        try {
            await fn();
            if (ok) toast.success(ok);
        } catch (err) {
            toast.error(err.message);
        }
    }
    const remove = (id) => run(async () => {
        await api(`/targets/${id}`, { method: 'DELETE' });
        removing.value = '';
        await store.refresh();
    }, t('已移除'));
    const changed = () => toast.success(t('密码已修改，其他设备需要重新登录'));
    function view(steamid) {
        store.choose(steamid);
        router.push('/');
    }
    const logout = () => run(async () => {
        await api('/logout', { method: 'POST' });
        store.user = false;
        store.typedPassword = '';
        router.replace('/login');
    });
</script>

<template>
    <h1 class="mb-6 text-xl font-semibold">{{ t('设置') }}</h1>
    <div class="space-y-10">
        <section>
            <h2 class="mb-3 text-base font-semibold">{{ t('目标') }}</h2>
            <p class="text-muted-foreground mb-3">{{ t('可以加多个，页面一次只看一个。不在看的目标也会继续记录。') }}</p>
            <AddTarget :autofocus="adding" />
            <ul class="mt-3 divide-y">
                <li v-for="p in store.targets" :key="p.steamid" class="flex flex-wrap items-center gap-3 py-2.5">
                    <Person :person="p" />
                    <span class="min-w-0 flex-1 truncate font-medium">{{ p.name }}<span v-if="p.steamid === store.target?.steamid" class="text-muted-foreground ml-2 font-normal">{{ t('当前') }}</span></span>
                    <template v-if="removing === p.steamid">
                        <span class="text-muted-foreground">{{ t('会删除此人和不再相关好友的全部记录') }}</span>
                        <Button variant="destructive" size="sm" @click="remove(p.steamid)">{{ t('确认移除') }}</Button>
                        <Button variant="ghost" size="sm" @click="removing = ''">{{ t('取消') }}</Button>
                    </template>
                    <template v-else>
                        <Button v-if="p.steamid !== store.target?.steamid" variant="outline" size="sm" @click="view(p.steamid)">{{ t('切换') }}</Button>
                        <Button variant="ghost" size="sm" @click="removing = p.steamid">{{ t('移除') }}</Button>
                    </template>
                </li>
            </ul>
        </section>
        <section v-if="store.status">
            <h2 class="mb-3 text-base font-semibold">Steam API Key</h2>
            <p v-if="store.status.key_from_env">{{ t('已设置，写在服务器的 .env 里，要更换请到那里修改后重启。') }}</p>
            <SteamKey v-else-if="editingKey || !store.status.key" @saved="editingKey = false; toast.success(t('Key 已保存'))" />
            <p v-else class="flex items-center gap-3">{{ t('已设置') }}<Button variant="outline" size="sm" @click="editingKey = true">{{ t('更换') }}</Button></p>
        </section>
        <section v-if="store.status">
            <h2 class="mb-3 text-base font-semibold">Leetify API Key</h2>
            <p v-if="store.status.leetify_key_from_env">{{ t('已设置，写在服务器的 .env 里，要更换请到那里修改后重启。') }}</p>
            <LeetifyKey v-else-if="editingLeetify || !store.status.leetify_key" @saved="editingLeetify = false; toast.success(t('Key 已保存'))" />
            <p v-else class="flex items-center gap-3">{{ t('已设置') }}<Button variant="outline" size="sm" @click="editingLeetify = true">{{ t('更换') }}</Button></p>
        </section>
        <section v-if="store.status">
            <h2 class="mb-3 text-base font-semibold">{{ t('采集情况') }}</h2>
            <dl class="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2">
                <dt class="text-muted-foreground">{{ t('最近一次状态采样') }}</dt><dd>{{ ago(store.status.last_poll, store.now) }}</dd>
                <dt class="text-muted-foreground">{{ t('今天的 Steam 请求') }}</dt><dd>{{ store.status.calls.toLocaleString() }} / 100,000</dd>
                <dt class="text-muted-foreground">{{ t('社区页面') }}</dt>
                <dd>{{ store.status.community_paused_until ? t('Steam 暂时限制访问，{time} 后继续', { time: clock(store.status.community_paused_until) }) : t('正常') }}</dd>
            </dl>
            <details class="mt-4"><summary class="cursor-pointer">{{ t('各项内容的更新时间') }}</summary>
            <table class="mt-2 w-full">
                <thead class="text-muted-foreground text-left"><tr class="border-b"><th class="py-2 font-medium">{{ t('项目') }}</th><th class="font-medium">{{ t('账号数') }}</th><th class="font-medium">{{ t('下次更新') }}</th><th class="font-medium">{{ t('等待重试') }}</th></tr></thead>
                <tbody>
                    <tr v-for="j in store.status.jobs" :key="j.kind" class="border-b last:border-b-0">
                        <td class="py-2">{{ t(JOBS[j.kind] ?? j.kind) }}</td><td>{{ j.total }}</td>
                        <td>{{ j.next <= store.status.now ? t('马上') : clock(j.next) }}</td><td :class="j.failing ? 'text-warn' : ''">{{ j.failing || t('无') }}</td>
                    </tr>
                </tbody>
            </table></details>
        </section>
        <DataSettings />
        <section>
            <h2 class="mb-3 text-base font-semibold">{{ t('语言') }}</h2>
            <div class="flex gap-2" role="group" :aria-label="t('语言')"><Button v-for="[k, text] in [['zh', '简体中文'], ['en', 'English']]" :key="k" size="sm" :variant="lang === k ? 'default' : 'outline'" :aria-pressed="lang === k" @click="setLang(k)">{{ text }}</Button></div>
        </section>
        <section>
            <h2 class="mb-3 text-base font-semibold">{{ t('外观') }}</h2>
            <div class="flex gap-2" role="group" :aria-label="t('外观')" >
                <Button v-for="[k, text] in [['system', '跟随系统'], ['light', '浅色'], ['dark', '深色']]" :key="k" size="sm" :variant="theme === k ? 'default' : 'outline'" :aria-pressed="theme === k" @click="applyTheme(k)">{{ t(text) }}</Button>
            </div>
        </section>
        <section>
            <h2 class="mb-1 text-base font-semibold">{{ t('登录密码') }}</h2>
            <p v-if="store.initialPassword" class="text-warn mb-3">{{ t('还在用初始密码，建议改掉。') }}</p>
            <ChangePassword class="mt-3" @changed="changed"><Button type="button" variant="outline" @click="logout">{{ t('退出登录') }}</Button></ChangePassword>
        </section>
    </div>
</template>
