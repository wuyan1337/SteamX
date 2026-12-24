import { createPinia } from 'pinia';
import { createApp } from 'vue';
import { createRouter, createWebHistory } from 'vue-router';
import App from './App.vue';
import { setUnauthorizedHandler } from './lib/api';
import { lang, setLang, t } from './lib/i18n';
import { applyTheme } from './lib/theme';
import { useStore } from './store';
import './styles/globals.css';

applyTheme();
setLang(lang.value);
const router = createRouter({
    history: createWebHistory(import.meta.env.BASE_URL),
    routes: [
        { path: '/', name: 'home', component: () => import('./views/Home.vue') },
        { path: '/people', name: 'people', component: () => import('./views/People.vue') },
        { path: '/u/:id', name: 'profile', props: true, component: () => import('./views/Profile.vue') },
        { path: '/stats', name: 'stats', component: () => import('./views/Stats.vue') },
        { path: '/settings', name: 'settings', component: () => import('./views/Settings.vue') },
        { path: '/setup', name: 'setup', component: () => import('./views/Setup.vue') },
        { path: '/login', name: 'login', component: () => import('./views/Login.vue') },
        { path: '/:rest(.*)', redirect: '/' }
    ],
    scrollBehavior: (_to, _from, saved) => saved ?? { top: 0 }
});
const app = createApp(App).use(createPinia()).use(router);
app.config.globalProperties.t = t; // 模板里直接用 t()
const store = useStore();

setUnauthorizedHandler(() => {
    store.user = false;
    if (router.currentRoute.value.name !== 'login') router.replace('/login');
});
router.beforeEach(async (to) => {
    if (store.user === null) await store.check().catch(() => (store.user = false));
    if (!store.user && to.name !== 'login') return '/login';
    if (store.user && to.name === 'login') return '/';
});
app.mount('#app');
