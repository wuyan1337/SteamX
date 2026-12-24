<script setup>
    import { onMounted, ref } from 'vue';
    import { toast } from 'vue-sonner';
    import { Button } from '@/components/ui/button';
    import { api } from '@/lib/api';
    import { ago } from '@/lib/format';
    import { t } from '@/lib/i18n';

    const info = ref(null);
    const KEEP = [[90, '90 天'], [180, '半年'], [365, '一年'], [730, '两年'], [0, '一直保留']];
    async function keep(event) {
        const days = Number(event.target.value);
        try {
            await api('/data', { method: 'PUT', body: { retention_days: days } });
            info.value.retention_days = days;
            toast.success(t('已保存，下次每日清理时生效'));
        } catch (err) {
            event.target.value = info.value.retention_days;
            toast.error(err.message);
        }
    }
    onMounted(async () => (info.value = await api('/data').catch(() => null)));
    const base = import.meta.env.BASE_URL;
</script>

<template>
    <section v-if="info">
        <h2 class="mb-3 text-base font-semibold">{{ t('数据') }}</h2>
        <dl class="grid grid-cols-[auto_1fr] items-center gap-x-6 gap-y-2">
            <dt class="text-muted-foreground">{{ t('明细保留多久') }}</dt>
            <dd><select :value="info.retention_days" class="border-input bg-background h-9 rounded-md border px-2" :aria-label="t('明细保留多久')" @change="keep"><option v-for="[d, text] in KEEP" :key="d" :value="d">{{ t(text) }}</option></select></dd>
            <dt class="text-muted-foreground">{{ t('占用空间') }}</dt><dd>{{ (info.size / 1048576).toFixed(1) }} MB</dd>
            <dt class="text-muted-foreground">{{ t('自动备份') }}</dt>
            <dd :class="info.backup_failed ? 'text-warn' : ''">{{ info.backup_failed ? t('上次备份失败，请看服务器日志') : info.last_backup ? t('每天一次，留 7 份。上次：{time}', { time: ago(info.last_backup) }) : t('每天一次，留 7 份') }}</dd>
        </dl>
        <Button as="a" variant="outline" size="sm" class="mt-4" :href="`${base}api/export`" download>{{ t('导出全部数据') }}</Button>
        <p class="text-muted-foreground mt-2">{{ t('导出的是 SQLite 文件，不含密码和 Key。') }}</p>
    </section>
</template>
