// Structured options editor for list (choice) field types.
//
// The Django form keeps the options in a hidden CharField (`choices_text`, one
// option per line — parsed server-side in FieldDefinitionForm.clean()). This
// script builds a chip editor on top of that hidden field and only reveals it
// when the selected field type is a list type (choice / multichoice). No more
// free-text typing into a textarea.
(function () {
    const gettext = window.gettext || function (s) { return s; };

    document.addEventListener('DOMContentLoaded', function () {
        const editor = document.getElementById('choicesEditor');
        if (!editor) return;

        const store = document.getElementById(editor.getAttribute('data-store'));
        const typeSelect = document.getElementById(editor.getAttribute('data-type-select'));
        const listTypes = (editor.getAttribute('data-list-types') || '').split(',');
        const input = document.getElementById('choicesInput');
        const addBtn = document.getElementById('choicesAdd');
        const chips = document.getElementById('choicesChips');
        if (!store || !typeSelect || !input || !addBtn || !chips) return;

        function parse() {
            return (store.value || '').split('\n')
                .map(function (s) { return s.trim(); })
                .filter(function (s) { return s.length; });
        }

        let options = parse();

        function persist() {
            store.value = options.join('\n');
            store.dispatchEvent(new Event('change'));
        }

        function render() {
            chips.innerHTML = '';
            options.forEach(function (opt, index) {
                const chip = document.createElement('span');
                chip.className = 'badge text-bg-light border d-inline-flex align-items-center gap-1 py-2';
                const text = document.createElement('span');
                text.textContent = opt;
                chip.appendChild(text);
                const rm = document.createElement('button');
                rm.type = 'button';
                rm.className = 'btn-close btn-close-sm';
                rm.style.fontSize = '.6rem';
                rm.setAttribute('aria-label', gettext('Entfernen'));
                rm.addEventListener('click', function () {
                    options.splice(index, 1);
                    persist();
                    render();
                });
                chip.appendChild(rm);
                chips.appendChild(chip);
            });
            if (!options.length) {
                const empty = document.createElement('span');
                empty.className = 'text-muted small';
                empty.textContent = gettext('Noch keine Optionen.');
                chips.appendChild(empty);
            }
        }

        function addOption() {
            const value = (input.value || '').trim();
            if (!value) return;
            if (options.indexOf(value) === -1) {
                options.push(value);
                persist();
                render();
            }
            input.value = '';
            input.focus();
        }

        addBtn.addEventListener('click', addOption);
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') { e.preventDefault(); addOption(); }
        });

        function toggle() {
            const isList = listTypes.indexOf(typeSelect.value) !== -1;
            editor.classList.toggle('d-none', !isList);
        }
        typeSelect.addEventListener('change', toggle);

        render();
        toggle();
    });
})();

// Default value editor: shows an input matching the selected field type and
// mirrors its value into the hidden `default_text` field, which the server
// validates like an item value (multiple choice: one option per line).
(function () {
    const gettext = window.gettext || function (s) { return s; };
    const INPUTS = {
        number: { type: 'number', step: '1' },
        decimal: { type: 'number', step: 'any' },
        price: { type: 'number', step: '0.01' },
        year: { type: 'number', step: '1', min: '0', max: '9999' },
        date: { type: 'date' },
        time: { type: 'time' },
        datetime: { type: 'datetime-local' },
        url: { type: 'url' },
        email: { type: 'email' },
    };

    function lines(text) {
        return (text || '').split('\n')
            .map(function (s) { return s.trim(); })
            .filter(function (s) { return s.length; });
    }

    document.addEventListener('DOMContentLoaded', function () {
        const editor = document.getElementById('defaultEditor');
        if (!editor) return;
        const holder = document.getElementById('defaultControl');
        const store = document.getElementById(editor.getAttribute('data-store'));
        const typeSelect = document.getElementById(editor.getAttribute('data-type-select'));
        const choicesStore = document.getElementById(editor.getAttribute('data-choices-store'));
        if (!holder || !store || !typeSelect || !choicesStore) return;

        function element(tag, attributes) {
            const el = document.createElement(tag);
            Object.keys(attributes).forEach(function (name) { el.setAttribute(name, attributes[name]); });
            return el;
        }

        function checkbox(id, label, checked) {
            const row = element('div', { class: 'form-check' });
            const box = element('input', { type: 'checkbox', class: 'form-check-input', id: id });
            box.checked = checked;
            const text = element('label', { class: 'form-check-label', for: id });
            text.textContent = label;
            row.append(box, text);
            holder.appendChild(row);
            return box;
        }

        // Each builder fills the holder and returns a function reading the value.
        function buildSelect(options) {
            const select = element('select', { class: 'form-select', id: 'defaultInput' });
            select.add(new Option(gettext('— kein Standardwert —'), ''));
            options.forEach(function (option) { select.add(new Option(option, option)); });
            select.value = options.indexOf(store.value) !== -1 ? store.value : '';
            holder.appendChild(select);
            return function () { return select.value; };
        }

        function buildCheckboxes(options) {
            const chosen = lines(store.value);
            const boxes = options.map(function (option, index) {
                return checkbox(index ? 'defaultInput' + index : 'defaultInput', option,
                    chosen.indexOf(option) !== -1);
            });
            if (!options.length) {
                const empty = element('span', { class: 'text-muted small' });
                empty.textContent = gettext('Noch keine Optionen.');
                holder.appendChild(empty);
            }
            return function () {
                return options.filter(function (_option, index) { return boxes[index].checked; }).join('\n');
            };
        }

        function buildInput(type) {
            const input = type === 'textarea'
                ? element('textarea', { rows: '3' })
                : element('input', INPUTS[type] || { type: 'text' });
            input.id = 'defaultInput';
            input.className = 'form-control';
            input.value = store.value;
            holder.appendChild(input);
            return function () { return input.value; };
        }

        let read = null;

        function build() {
            const type = typeSelect.value;
            holder.innerHTML = '';
            editor.classList.toggle('d-none', type === 'image' || type === 'file');
            if (type === 'choice') {
                read = buildSelect(lines(choicesStore.value));
            } else if (type === 'multichoice') {
                read = buildCheckboxes(lines(choicesStore.value));
            } else if (type === 'boolean') {
                const box = checkbox('defaultInput', gettext('Bei neuen Gegenständen angekreuzt'),
                    store.value === 'true');
                read = function () { return box.checked ? 'true' : ''; };
            } else {
                read = buildInput(type);
            }
            sync(); // drops a value the new type or the changed options don't allow
        }

        function sync() { store.value = read(); }

        holder.addEventListener('input', sync);
        holder.addEventListener('change', sync);
        typeSelect.addEventListener('change', build);
        choicesStore.addEventListener('change', build);
        build();
    });
})();
