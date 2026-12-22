/* Shared public catalogue. Account changes only affect the dependent ticket list. */
const eventPicker = (() => {
    const rows = new Map();
    const controls = new Map();
    const revision = {order: 0, presale: 0, resale: 0};
    let loading = false, finished = false, total = 0, page = 1, read = 0;
    let message = '点击「查询全部」加载活动，也可直接输入活动 ID。';
    const element = (mode, key) => document.getElementById(mode + '-' + key);
    const compact = s => s.toLowerCase().replace(/\s+/g, '');

    function showStatus(ui) {
        let count = ui.select.options.length - 1;
        const selected = ui.select.value;
        if (selected && !rows.get(selected)?.search.includes(compact(ui.filter.value))) count--;
        ui.status.textContent = ui.filter.value ? message + '　匹配 ' + count + ' 项' : message;
    }

    function report(text) {
        message = text;
        for (const ui of controls.values()) {
            ui.load.disabled = loading;
            ui.load.textContent = loading ? '加载中…' : finished ? '重新查询' : page > 1 ? '继续查询' : '查询全部';
            showStatus(ui);
        }
    }

    function append(ui, events) {
        const term = compact(ui.filter.value);
        const selected = ui.select.value;
        const fragment = document.createDocumentFragment();
        for (const item of events) {
            if (item.id === selected) {
                ui.select.selectedOptions[0].textContent = item.label;
                continue;
            }
            if (!item.search.includes(term)) continue;
            fragment.append(new Option(item.label, item.id));
        }
        ui.select.append(fragment);
    }

    function render(ui) {
        const selected = ui.select.value;
        const current = ui.select.selectedOptions[0]?.textContent;
        ui.select.replaceChildren(new Option("请选择活动", ""));
        if (selected) {
            ui.select.add(new Option(rows.get(selected)?.label || current, selected));
            ui.select.value = selected;
        }
        append(ui, rows.values());
        showStatus(ui);
    }

    async function query() {
        if (loading) return;
        if (finished || page > 500) {
            rows.clear();
            page = 1;
            read = 0;
            finished = false;
            controls.forEach(render);
        }
        loading = true;
        report('正在查询活动…');
        try {
            while (page <= 500) {
                const result = await apiRequest('/api/ticket/events?page=' + page);
                if (!result.success) {
                    report('已加载 ' + rows.size + ' 项。' + (result.error || '查询失败，请重试。'));
                    return;
                }
                const data = result.data;
                if (data?.page !== page || !Array.isArray(data.events) || !Number.isInteger(data.total)) {
                    throw new Error('invalid page');
                }
                total = data.total;
                const added = [];
                for (const item of data.events) {
                    if (!/^[0-9]{1,10}$/.test(item.id) || rows.has(item.id)) continue;
                    const label = [item.name, item.city, item.date, 'ID ' + item.id,
                                   item.ended ? '已结束' : ''].filter(Boolean).join(' · ');
                    const entry = {id: item.id, label, search: compact(label)};
                    rows.set(item.id, entry);
                    added.push(entry);
                }
                if (!added.length && read < total) throw new Error('repeated page');
                controls.forEach(ui => append(ui, added));
                read += data.events.length;
                page++;
                report('已读取 ' + read + ' / ' + total + ' 项，可先选择活动。');
                if (read >= total) {
                    finished = true;
                    report('已加载 ' + rows.size + ' 个活动' + (read > rows.size ? '（已去重）' : '') + '。');
                    return;
                }
                await new Promise(resolve => setTimeout(resolve, 1000));
            }
            throw new Error('limit');
        } catch {
            report('已加载 ' + rows.size + ' 项。列表不完整，请重试或输入 ID。');
        } finally {
            loading = false;
            report(message);
        }
    }

    function reset(mode, clearBuyer = true) {
        revision[mode]++;
        element(mode, 'ticket-id').value = '';
        element(mode, 'ticket-list').textContent = '请选择活动后查询票种';
        if (clearBuyer) {
            element(mode, 'purchaser-ids').value = '';
            element(mode, 'purchaser-list').textContent = '点击加载购买人';
        }
    }

    function choose(mode, id, label) {
        const select = element(mode, 'event-id');
        select.value = id;
        if (select.value !== id) {
            select.add(new Option(label || rows.get(id)?.label || '活动 ID ' + id, id));
            select.value = id;
        }
        reset(mode);
    }

    function init() {
        for (const mode of ['order','presale','resale']) {
            const select = element(mode, 'event-id');
            const filter = element(mode, 'event-filter');
            const load = element(mode, 'event-load');
            const status = element(mode, 'event-status');
            const env = element(mode, 'env-select');
            const ui = {select, filter, load, status};
            controls.set(mode, ui);
            load.addEventListener('click', query);
            filter.addEventListener('input', () => {
                const label = select.selectedOptions[0]?.textContent || '';
                if (select.value && !compact(label).includes(compact(filter.value))) {
                    select.value = '';
                    reset(mode);
                }
                render(ui);
            });
            filter.addEventListener('keydown', event => {
                if (event.key !== 'Enter' || event.isComposing) return;
                event.preventDefault();
                const id = filter.value.trim();
                if (/^[1-9]\d{0,9}$/.test(id)) {
                    choose(mode, id);
                    if (env.value) loadSnipeTickets(mode);
                } else if (!rows.size) query();
            });
            select.addEventListener('change', () => {
                reset(mode);
                if (env.value && select.value) loadSnipeTickets(mode);
            });
            env.addEventListener('change', () => {
                reset(mode);
                if (env.value && select.value) loadSnipeTickets(mode);
                else if (env.value && !rows.size) query();
            });
            status.textContent = message;
        }
    }
    return {init, choose, reset, revision};
})();
