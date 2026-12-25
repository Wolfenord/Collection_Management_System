// Collection page: tab deep links, bulk selection and field reordering.
(function () {
    const $ = function (id) { return document.getElementById(id); };

    // Tabs are linkable (#fields, #types), so saving a field returns to the
    // field list instead of the item list.
    function openTabFromHash() {
        const button = document.querySelector('[data-bs-target="#tab-' + location.hash.slice(1) + '"]');
        if (button && window.bootstrap) window.bootstrap.Tab.getOrCreateInstance(button).show();
    }
    if (/^#(items|fields|types)$/.test(location.hash)) openTabFromHash();
    window.addEventListener('hashchange', function () {
        if (/^#(items|fields|types)$/.test(location.hash)) openTabFromHash();
    });
    document.querySelectorAll('[data-bs-target^="#tab-"]').forEach(function (button) {
        button.addEventListener('shown.bs.tab', function () {
            const name = button.getAttribute('data-bs-target').replace('#tab-', '');
            history.replaceState(null, '', name === 'items' ? location.pathname + location.search : '#' + name);
        });
    });

    // Bulk selection: the bar opens as soon as something is ticked. In the card
    // view and on phones the checkboxes only appear after "Auswählen".
    const form = $('bulkForm');
    if (form) {
        const bar = $('bulkBar');
        const all = $('bulkAll');
        const toggle = $('selectToggle');
        const boxes = Array.from(form.querySelectorAll('[data-bulk-item]'));

        const sync = function () {
            const selected = boxes.filter(function (b) { return b.checked; }).length;
            $('bulkCount').textContent = selected;
            bar.classList.toggle('is-open', selected > 0 || form.classList.contains('select-mode'));
            bar.querySelectorAll('[type="submit"]').forEach(function (b) { b.disabled = !selected; });
            if (all) {
                all.checked = selected === boxes.length;
                all.indeterminate = selected > 0 && selected < boxes.length;
            }
        };
        const setAll = function (checked) {
            boxes.forEach(function (b) { b.checked = checked; });
            sync();
        };
        boxes.forEach(function (b) { b.addEventListener('change', sync); });
        if (all) all.addEventListener('change', function () { setAll(all.checked); });
        $('bulkSelectAll').addEventListener('click', function () {
            setAll(!boxes.every(function (b) { return b.checked; }));
        });
        if (toggle) {
            toggle.addEventListener('click', function () {
                const on = form.classList.toggle('select-mode');
                toggle.classList.toggle('active', on);
                toggle.setAttribute('aria-pressed', on);
                if (!on) setAll(false);
                sync();
            });
            // While selecting, a tap anywhere on a card or phone row ticks it.
            form.addEventListener('click', function (e) {
                if (!form.classList.contains('select-mode') || e.target.closest('label, input, button, select')) return;
                const box = (e.target.closest('.item-card, tr') || form).querySelector('[data-bulk-item]');
                if (!box || !e.target.closest('.item-card, tr[data-item-id]')) return;
                e.preventDefault();
                box.checked = !box.checked;
                sync();
            });
        }
        sync();
    }

    // Drag & drop order of the fields.
    const tbody = $('fieldsSortable');
    const url = tbody && tbody.getAttribute('data-reorder-url');
    if (url && window.Sortable) {
        const csrf = function () {
            const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
            return m ? decodeURIComponent(m[1]) : '';
        };
        window.Sortable.create(tbody, {
            handle: '.drag-handle',
            animation: 150,
            onEnd: function () {
                const order = Array.from(tbody.querySelectorAll('tr[data-field-id]'))
                    .map(function (tr) { return tr.dataset.fieldId; });
                fetch(url, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
                    body: JSON.stringify({ order: order }),
                }).catch(function () { /* keep silent; reload reflects saved order */ });
            },
        });
    }
})();
