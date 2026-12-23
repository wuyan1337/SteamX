<script setup>
    import { onMounted, ref } from 'vue';
    import { toast } from 'vue-sonner';
    import { Button } from '@/components/ui/button';
    import { Input } from '@/components/ui/input';
    import { api } from '@/lib/api';
    import { t } from '@/lib/i18n';

    const SOURCES = [
        ['faceit', 'FACEIT', 'https://developers.faceit.com/apps', '等级、ELO、战绩'], ['leetify', 'Leetify', 'https://leetify.com/app/developer', 'CS2 分段和各项评分'],
        ['steamladder', 'SteamLadder', 'https://steamladder.com/user/settings/api', '等级、游戏数、时长排名']
    ];
    const enabled = ref(null);
    const editing = ref('');
    const key = ref('');
    const busy = ref(false);

    async function save(source, value) {
        busy.value = true;
        try {
            await api(`/external/${source}`, { method: 'PUT', body: { key: value } });
            enabled.value = { ...enabled.value, [source]: !!value };
            editing.value = key.value = '';
            toast.success(value ? t('Key 已保存') : t('Key 已移除'));
        } catch (err) {
            toast.error(err.message);
        } finally {
            busy.value = false;
        }
    }
    onMounted(async () => (enabled.value = await api('/external').catch(() => null)));
</script>

<template>
    <section v-if="enabled">
        <h2 class="mb-1 text-base font-semibold">{{ t('外部信息') }}</h2>
        <p class="text-muted-foreground mb-2">{{ t('可选。填上 Key 后，个人页的“外部信息”里会直接显示数据。只在你打开时查询。') }}</p>
        <ul class="divide-y">
            <li v-for="[id, name, url, what] in SOURCES" :key="id" class="py-3">
                <div class="flex flex-wrap items-center gap-3">
                    <span class="min-w-0 flex-1"><span class="font-medium">{{ name }}</span><span class="text-muted-foreground ml-2">{{ t(what) }}</span></span>
                    <template v-if="editing !== id">
                        <Button v-if="enabled[id]" variant="ghost" size="sm" @click="save(id, '')">{{ t('移除') }}</Button>
                        <Button variant="outline" size="sm" @click="editing = id; key = ''">{{ enabled[id] ? t('更换') : t('填 Key') }}</Button>
                    </template>
                </div>
                <form v-if="editing === id" class="mt-3" @submit.prevent="save(id, key)">
                    <div class="flex gap-2"><Input v-model="key" type="password" autocomplete="off" required autofocus :aria-label="`${name} Key`" /><Button type="submit" :disabled="busy">{{ busy ? t('验证中…') : t('验证并保存') }}</Button><Button type="button" variant="ghost" @click="editing = ''">{{ t('取消') }}</Button></div>
                    <a :href="url" target="_blank" rel="noreferrer" class="text-muted-foreground mt-2 inline-block underline underline-offset-2">{{ t('去 {name} 申请 Key', { name }) }}</a>
                </form>
            </li>
        </ul>
    </section>
</template>
