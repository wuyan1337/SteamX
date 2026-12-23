<script setup>
    import { Pencil } from '@lucide/vue';
    import { ref } from 'vue';
    import { toast } from 'vue-sonner';
    import { Badge } from '@/components/ui/badge';
    import { Button } from '@/components/ui/button';
    import { Input } from '@/components/ui/input';
    import { api } from '@/lib/api';
    import { t } from '@/lib/i18n';

    const props = defineProps({ profile: { type: Object, required: true } });
    const emit = defineEmits(['saved']);
    const editing = ref(false);
    const note = ref('');
    const tags = ref('');

    function start() {
        note.value = props.profile.note;
        tags.value = props.profile.tags.join(' ');
        editing.value = true;
    }
    async function save() {
        const list = [...new Set(tags.value.split(/[\s,，、]+/).filter(Boolean))];
        try {
            await api(`/profiles/${props.profile.steamid}/note`, { method: 'PUT', body: { note: note.value, tags: list } });
            emit('saved', { note: note.value.trim(), tags: list });
            editing.value = false;
        } catch (err) {
            toast.error(err.message);
        }
    }
</script>

<template>
    <form v-if="editing" class="mb-4 grid max-w-lg gap-2" @submit.prevent="save">
        <label class="grid gap-1">{{ t('标签，用空格分开') }}<Input v-model="tags" autofocus /></label>
        <label class="grid gap-1">{{ t('备注') }}<textarea v-model="note" rows="2" maxlength="1000" class="border-input bg-background rounded-md border px-3 py-2" /></label>
        <div class="flex gap-2"><Button type="submit" size="sm">{{ t('保存') }}</Button><Button type="button" variant="ghost" size="sm" @click="editing = false">{{ t('取消') }}</Button></div>
    </form>
    <div v-else class="mb-3 flex flex-wrap items-center gap-2">
        <Badge v-for="x in profile.tags" :key="x" variant="secondary">{{ x }}</Badge>
        <span v-if="profile.note" class="whitespace-pre-line">{{ profile.note }}</span>
        <Button variant="ghost" size="sm" class="text-muted-foreground -ml-2 first:ml-[-0.5rem]" @click="start"><Pencil />{{ profile.note || profile.tags.length ? t('编辑') : t('加备注或标签') }}</Button>
    </div>
</template>
