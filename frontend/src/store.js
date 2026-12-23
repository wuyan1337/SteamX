import { defineStore } from 'pinia';
import { computed, ref } from 'vue';
import { api } from './lib/api';

export const useStore = defineStore('app', () => {
    const user = ref(null); // null 表示还没查过
    const initialPassword = ref(false);
    const people = ref([]);
    const loaded = ref(false);
    const error = ref('');
    const status = ref(null);
    const now = ref(Date.now() / 1000);
    const targets = computed(() => people.value.filter((p) => p.role === 'target'));

    async function check() {
        const me = await api('/me');
        user.value = me.ok;
        initialPassword.value = me.initial;
    }

    async function refresh() {
        if (!user.value) return;
        try {
            [people.value, status.value] = await Promise.all([api('/people'), api('/status')]);
            loaded.value = true;
            error.value = '';
        } catch (err) {
            error.value = err.message;
        }
        now.value = Date.now() / 1000;
    }

    return { user, initialPassword, people, loaded, error, status, now, targets, check, refresh };
});
