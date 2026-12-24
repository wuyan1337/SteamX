<script setup>
    import { ref } from 'vue';
    import { Button } from '@/components/ui/button';
    import { Input } from '@/components/ui/input';
    import { api } from '@/lib/api';
    import { useStore } from '@/store';

    const props = defineProps({ path: { type: String, required: true }, label: { type: String, required: true }, placeholder: { type: String, required: true } });
    const emit = defineEmits(['saved']);
    const store = useStore();
    const key = ref('');
    const error = ref('');
    const busy = ref(false);

    async function save() {
        busy.value = true;
        error.value = '';
        try {
            await api(props.path, { method: 'POST', body: { key: key.value } });
            key.value = '';
            await store.refresh();
            emit('saved');
        } catch (err) {
            error.value = err.message;
        } finally {
            busy.value = false;
        }
    }
</script>

<template>
    <form @submit.prevent="save">
        <p class="mb-3"><slot /></p>
        <div class="flex gap-2">
            <Input v-model="key" type="password" autocomplete="off" required :placeholder="placeholder" :aria-label="label" />
            <Button type="submit" :disabled="busy">{{ busy ? t('验证中…') : t('验证并保存') }}</Button>
        </div>
        <p v-if="error" role="alert" class="text-destructive mt-2">{{ error }}</p>
        <p class="text-muted-foreground mt-2">{{ t('Key 只保存在你的服务器上，保存后不再显示。') }}</p>
    </form>
</template>
