let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) {
    onUnauthorized = fn;
}

export async function api(path, { method = 'GET', body } = {}) {
    let resp;
    try {
        resp = await fetch(`/api${path}`, {
            method,
            headers: { 'x-steamx': '1', ...(body ? { 'content-type': 'application/json' } : {}) },
            body: body ? JSON.stringify(body) : undefined
        });
    } catch {
        throw new Error('连不上 SteamX 服务');
    }
    const data = await resp.json().catch(() => null);
    if (resp.status === 401) onUnauthorized();
    if (!resp.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : `请求失败（${resp.status}）`);
    return data;
}
