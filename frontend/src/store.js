import { defineStore } from 'pinia';
import { computed, ref } from 'vue';
import { api } from './lib/api';

export const useStore = defineStore('app', () => {
    const user = ref(null); // null 表示还没查过
    const initialPassword = ref(false);
    const typedPassword = ref(''); // 只在内存里，首次引导改密码时免得再输一遍
    const everyone = ref([]);
    const loaded = ref(false);
    const error = ref('');
    const status = ref(null);
    const now = ref(Date.now() / 1000);
    const chosen = ref(localStorage.getItem('target') ?? '');

    const targets = computed(() => everyone.value.filter((p) => p.role === 'target'));
    /** 当前目标。页面上的好友、动态都只属于他。 */
    const target = computed(() => targets.value.find((p) => p.steamid === chosen.value) ?? targets.value[0] ?? null);
    const people = computed(() => everyone.value.filter((p) => target.value && p.targets.includes(target.value.steamid)));
    const needsSetup = computed(() => loaded.value && (!status.value.key || !targets.value.length));
    /** 刚添加、名字还没读到。 */
    const reading = computed(() => !!target.value && target.value.name === target.value.steamid);

    function choose(steamid) {
        chosen.value = steamid;
        localStorage.setItem('target', steamid);
    }

    async function check() {
        const me = await api('/me');
        user.value = me.ok;
        initialPassword.value = me.initial;
    }

    async function refresh() {
        if (!user.value) return;
        try {
            const [people, state] = await Promise.all([api('/people'), api('/status')]);
            everyone.value = people;
            status.value = state;
            loaded.value = true;
            error.value = '';
        } catch (err) {
            error.value = err.message;
        }
        now.value = Date.now() / 1000;
    }

    async function addTarget(text) {
        const { steamid } = await api('/targets', { method: 'POST', body: { target: text } });
        choose(steamid);
        await refresh();
        for (const s of [3, 8, 15, 25]) setTimeout(refresh, s * 1000); // 首次读取较快，不等半分钟一次的刷新
        return steamid;
    }

    return {
        user, initialPassword, typedPassword, everyone, people, loaded, error, status, now, targets, target, needsSetup, reading,
        choose, check, refresh, addTarget
    };
});
