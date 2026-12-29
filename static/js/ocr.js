// "Text aus Foto": read the text of a photographed title page and use the
// lines the user picks – as search text or as values of the item form.
//
// Opened by buttons with data-ocr:
//   data-ocr="search" data-ocr-target="#input"  put the text into the input
//                                               and submit its form
//   data-ocr="form"                             fill fields of #itemForm, or
//                                               search the external databases
//
// The recognition (Tesseract, static/vendor/tesseract/) runs in this browser;
// it is only loaded when the dialog is opened. The language is found out from a
// first reading (ocr-language.js) or chosen in the dialog.
(function () {
    const gettext = window.gettext || function (s) { return s; };
    const interpolate = window.interpolate || function (fmt, obj) {
        return fmt.replace(/%\((\w+)\)s/g, function (m, k) { return String(obj[k]); });
    };
    const MAX_SIDE = 2200;       // px; enough for small print, bearable on phones
    const PAGE = '3';            // Tesseract page segmentation: whole page
    const BLOCK = '6';           //   … and one block of text (marked area, clean sheet)
    const LETTERS = [26, 48];    // px; heights of the letters on the clean sheets (ocr-page.js)
    const NARROW_LETTER = 40;    // px; the same on the sheet for tall narrow letters
    const NARROW_WIDER = 1.8;    // times as wide are the letters on that sheet
    const NARROW_DOUBT = 5;      // confidence taken off its readings

    const MARGIN = 40;           // white border around a marked area
    // Title pages put small words on a line of their own; picking the lines
    // around them picks them as well.
    const SMALL_WORDS = /^(der|die|das|des|dem|den|und|oder|in|im|mit|zu|zur|zum|für|the|of|and|to|with|by|de|du|des|la|le|les|et|par|en|ex|ab|ad|и|въ?|о|объ?|съ?|къ?|του|της|των|και|περι|על|של|עם)$/iu;

    // Letters of old prints -> modern ones (same rules as text_match.py).
    function clean(text) {
        return text.replace(/ſ/g, 's').replace(/ꝛ/g, 'r').replace(/⸗/g, '-').replace(/[\u200e\u200f]/g, '')
            .replace(/\u0364/g, '\u0308').normalize('NFC').replace(/[\u0300-\u036f]/g, '')
            .replace(/[ \t]+/g, ' ').trim();
    }

    // Lines -> one text; a word divided at the line end is joined again.
    function joinLines(lines) {
        return lines.join('\n')
            .replace(/(\p{L})-\n(?!(?:und|oder|u)(?!\p{L}))(?=\p{Ll})/gu, '$1')
            .replace(/\s*\n\s*/g, ' ')
            .replace(/^[^\p{L}\p{N}„“"»(]+/u, '')
            .replace(/[\s,;:=–—-]+$/, '').replace(/(\p{L}{4})\.$/u, '$1');
    }

    // Grey values (one byte per pixel) <-> canvas
    function greyOf(source) {
        const px = source.getContext('2d', { willReadFrequently: true }).getImageData(0, 0, source.width, source.height).data;
        const grey = new Uint8Array(source.width * source.height);
        for (let i = 0; i < grey.length; i++) grey[i] = 0.3 * px[4 * i] + 0.59 * px[4 * i + 1] + 0.11 * px[4 * i + 2];
        return grey;
    }
    function canvasOf(grey, width, height) {
        const result = document.createElement('canvas');
        result.width = width; result.height = height;
        const ctx = result.getContext('2d'), px = ctx.createImageData(width, height);
        for (let i = 0; i < grey.length; i++) {
            px.data[4 * i] = px.data[4 * i + 1] = px.data[4 * i + 2] = grey[i];
            px.data[4 * i + 3] = 255;
        }
        ctx.putImageData(px, 0, 0);
        return result;
    }

    document.addEventListener('DOMContentLoaded', function () {
        const modalEl = document.getElementById('ocrModal');
        const triggers = document.querySelectorAll('[data-ocr]');
        if (!modalEl || !triggers.length || !window.bootstrap) return;
        if (!window.WebAssembly || !window.Worker) {
            triggers.forEach(function (btn) { btn.classList.add('d-none'); });
            return;
        }

        const $ = function (id) { return document.getElementById(id); };
        const modal = new window.bootstrap.Modal(modalEl);
        const canvas = $('ocrCanvas'), stage = $('ocrStage'), linesBox = $('ocrLines'), frame = $('ocrFrame');
        const textBox = $('ocrText'), statusBox = $('ocrStatus'), errorBox = $('ocrError');
        const searchBtn = $('ocrSearch'), video = $('ocrVideo'), areaBtn = $('ocrArea');
        const itemForm = $('itemForm'), languageBox = $('ocrLanguage');
        const autofillInput = $('autofillSearchInput');

        let mode = 'search', target = null;
        let lines = [];        // {text, box: {x0,y0,x1,y1}, on, el, usedFor}
        let prepared = null;   // flattened canvas the text is read from
        let flat = null;       // … and its grey values
        let worker = null, stream = null;  // {models, ready: Promise}
        let detected = '';     // language found out for this photo
        let run = 0;           // outdated recognitions are ignored
        let taken = false;     // something was used: the photo may be kept

        function setStatus(text, busy) {
            statusBox.textContent = text;
            if (busy) statusBox.insertAdjacentHTML('afterbegin', '<span class="spinner-border spinner-border-sm me-1"></span> ');
        }
        function showError(text) {
            errorBox.textContent = text;
            errorBox.classList.toggle('d-none', !text);
        }

        // --- Text recognition ------------------------------------------------
        function loadLibrary() {
            if (window.Tesseract) return Promise.resolve();
            return new Promise(function (resolve, reject) {
                const script = document.createElement('script');
                script.src = modalEl.dataset.lib;
                script.onload = resolve;
                script.onerror = function () { script.remove(); reject(new Error('library')); };
                document.head.appendChild(script);
            });
        }
        // One worker at a time: each needs a lot of memory on a phone.
        function getWorker(models) {
            const key = models.join('+');
            if (worker && worker.models === key) return worker.ready;
            const old = worker, absolute = function (path) { return new URL(path, window.location.href).href; };
            const gone = old ? old.ready.then(function (w) { return w.terminate(); }).catch(function () {}) : Promise.resolve();
            const next = { models: key };
            next.ready = gone.then(loadLibrary).then(function () {
                return window.Tesseract.createWorker(models, 1, {
                    workerPath: absolute(modalEl.dataset.worker),
                    corePath: absolute(modalEl.dataset.core),
                    langPath: absolute(modalEl.dataset.langPath),
                    workerBlobURL: false,
                    gzip: false,
                    cacheMethod: 'none',  // the service worker already caches /static/
                    errorHandler: function () { /* reported by the rejected promise */ },
                });
            });
            next.ready.catch(function () { if (worker === next) worker = null; });  // retry next time
            worker = next;
            return next.ready;
        }
        const chosenLanguage = function () { return languageBox.value || detected; };

        // A marked area is cut out and gets a border: letters touching the
        // edge of the picture are read badly.
        function cutOut(area) {
            const piece = document.createElement('canvas');
            piece.width = area.width + 2 * MARGIN;
            piece.height = area.height + 2 * MARGIN;
            const ctx = piece.getContext('2d');
            ctx.fillStyle = '#fff';
            ctx.fillRect(0, 0, piece.width, piece.height);
            ctx.drawImage(prepared, area.left, area.top, area.width, area.height,
                MARGIN, MARGIN, area.width, area.height);
            return piece;
        }

        function read(models, picture, mode) {
            return getWorker(models).then(function (tesseract) {
                return tesseract.setParameters({ tessedit_pageseg_mode: mode }).then(function () {
                    return tesseract.recognize(picture, {}, { blocks: true, text: false });
                });
            }).then(function (result) {
                const found = [];
                (result.data.blocks || []).forEach(function (block) {
                    block.paragraphs.forEach(function (paragraph) {
                        paragraph.lines.forEach(function (line) {
                            const text = window.CmsLanguage.repair(clean(line.text)), box = line.bbox;
                            if (text) found.push({ text: text, confidence: line.confidence, height: 0.8 * (box.y1 - box.y0), box: box });
                        });
                    });
                });
                return found;
            });
        }

        // The whole page is read three times (tall narrow letters once more): twice from clean sheets with
        // straight lines and letters of one size, once as it is. The first
        // sheet also tells the language, unless it was chosen.
        async function readPage(isCurrent) {
            const Language = window.CmsLanguage, German = Language.SETS.de.models;
            const w = prepared.width, h = prepared.height;
            const rows = window.CmsPage.findLines(flat, w, h), few = rows.length < 3;
            const sheets = few ? [] : LETTERS.map(function (letter) { return window.CmsPage.compose(flat, w, h, rows, letter); });
            const slim = few ? [] : window.CmsPage.narrow(rows);
            const slimSheet = slim.length && window.CmsPage.compose(flat, w, h, slim, NARROW_LETTER, NARROW_WIDER);
            const pictures = sheets.map(function (sheet) { return canvasOf(sheet.data, sheet.width, sheet.height); });
            const readFirst = function (models) { return few ? read(models, prepared, PAGE) : read(models, pictures[0], BLOCK); };
            let step = 0, first = null;
            const next = function () { step++; progress(step, Math.max(step, few ? 1 : LETTERS.length + (slimSheet ? 2 : 1))); };

            if (!languageBox.value) {
                next();
                first = await readFirst(German);
                const guess = Language.guess(first);
                detected = guess.language;
                if (!guess.sure && first.length) {
                    const probes = {};
                    for (const language of Object.keys(Language.PROBES)) {
                        if (!isCurrent()) return [];
                        setStatus(gettext('Sprache wird erkannt …'), true);
                        probes[language] = await readFirst(Language.PROBES[language]);
                    }
                    detected = Language.script(first, probes) || detected;
                }
                if (!isCurrent()) return [];
                showLanguage();
            }
            const set = Language.SETS[chosenLanguage()];
            if (first && set !== Language.SETS.de) { first = null; step = 0; }
            const passes = [{ models: set.models, behind: 0 }];
            if (set.extra && !few) passes.push({ models: set.extra, behind: set.behind });
            if (few) return first || readFirst(set.models);

            const readings = [];
            let page = [];
            for (const pass of passes) {
                for (let i = 0; i < pictures.length; i++) {
                    if (!isCurrent()) return [];
                    let found = pass.behind || i ? null : first;
                    if (!found) { next(); found = await read(pass.models, pictures[i], BLOCK); }
                    found.forEach(function (line) { line.confidence -= pass.behind; });
                    readings.push({ rows: sheets[i].rows, found: found });
                }
                if (pass.behind) continue;
                if (!isCurrent()) return [];
                if (slimSheet) {
                    next();
                    const found = await read(pass.models, canvasOf(slimSheet.data, slimSheet.width, slimSheet.height), BLOCK);
                    readings.push({ rows: slimSheet.rows, found: found, doubt: NARROW_DOUBT });
                    if (!isCurrent()) return [];
                }
                next();
                page = await read(pass.models, prepared, PAGE);
            }
            return window.CmsPage.fuse(rows, readings, page);
        }
        function showLanguage() {
            const option = detected && Array.from(languageBox.options).find(function (o) { return o.value === detected; });
            languageBox.options[0].textContent = option
                ? interpolate(gettext('Sprache automatisch: %(language)s'), { language: option.textContent }, true)
                : languageBox.options[0].dataset.label;
        }
        function progress(step, total) {
            setStatus(interpolate(gettext('Text wird gelesen … (Schritt %(step)s von %(total)s)'), { step: step, total: total }, true), true);
        }

        function recognise(area) {
            const current = ++run;
            showError('');
            setStatus(gettext('Text wird gelesen … (beim ersten Mal dauert es etwas länger)'), true);
            return Promise.resolve().then(function () {
                if (!area) return readPage(function () { return current === run; });
                return read(window.CmsLanguage.SETS[chosenLanguage() || 'de'].models, cutOut(area), BLOCK).then(function (found) {
                    found.forEach(function (f) {
                        f.box = { x0: f.box.x0 + area.left - MARGIN, x1: f.box.x1 + area.left - MARGIN,
                                  y0: f.box.y0 + area.top - MARGIN, y1: f.box.y1 + area.top - MARGIN };
                    });
                    return found;
                });
            }).then(function (result) {
                if (current !== run) return;
                const found = result.filter(function (line) {
                    // A crease or a piece of the frame beside the text: "| Title =".
                    line.text = line.text.replace(/^(?:[^\p{L}\p{N}\s&]+\s+)+|(?:\s+[^\p{L}\p{N}\s&]+)+$/gu, '');
                    // Ornaments and stains come out as a few odd characters. In
                    // a marked area there is text, however hard it is to read.
                    const letters = (line.text.match(/[\p{L}\p{N}]/gu) || []).length;
                    return letters >= 2 && letters >= line.text.length * 0.5 &&
                        (area || line.confidence >= (letters > 3 ? 30 : 72));
                });
                found.forEach(function (line) { line.on = Boolean(area); });
                if (area) {
                    lines = lines.filter(function (line) {
                        const x = (line.box.x0 + line.box.x1) / 2, y = (line.box.y0 + line.box.y1) / 2;
                        return !found.length || x < area.left || x > area.left + area.width ||
                            y < area.top || y > area.top + area.height;
                    });
                }
                lines = lines.concat(found).sort(function (a, b) { return a.box.y0 + a.box.y1 - b.box.y0 - b.box.y1; });
                drawLines();
                updateText();
                setStatus(found.length
                    ? gettext('Tippe die Zeilen an, die du brauchst.')
                    : gettext('Hier wurde kein Text erkannt. Ziehe mit „Bereich lesen“ einen Rahmen um den Text oder mache ein neues Foto.'));
                if (found.length && titlePageUrl) evaluate(current);
            }).catch(function () {
                if (current !== run) return;
                setStatus('');
                showError(gettext('Die Texterkennung konnte nicht geladen werden. Prüfe die Verbindung oder verwende einen aktuellen Browser.'));
            });
        }

        // --- Title, author, publisher … found by the server (title_page.py) ----
        const factsBox = $('ocrFacts'), factList = $('ocrFactList'), applyBtn = $('ocrApply');
        let titlePageUrl = '', fieldsUrl = '';
        let facts = {};        // attribute -> {fact, input, check, edited}

        function post(url, data) {
            const cookie = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
            const field = itemForm.querySelector('[name="csrfmiddlewaretoken"]');
            return fetch(url, {
                method: 'POST', credentials: 'same-origin', body: JSON.stringify(data),
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie ? decodeURIComponent(cookie[1]) : field.value },
            }).then(function (response) {
                return response.json().then(function (answer) {
                    if (!response.ok || !answer.ok) throw new Error(answer.error || '');
                    return answer;
                });
            });
        }
        function formInput(key) {
            const input = key && itemForm.elements.namedItem(key);
            return input && input.tagName ? input : null;
        }

        // First what the page itself says, then compared with the catalogues.
        function evaluate(current) {
            const sent = lines.map(function (line) {
                return { text: line.text, height: line.height, confidence: line.confidence };
            });
            post(titlePageUrl, { lines: sent }).then(function (answer) {
                if (current !== run) return null;
                showFacts(answer.suggestions);
                if (!answer.suggestions.length) return null;
                setStatus(gettext('Vergleiche mit Bibliothekskatalogen …'), true);
                return post(titlePageUrl, { lines: sent, catalogue: true }).then(function (better) {
                    if (current !== run) return;
                    showFacts(better.suggestions);
                    setStatus(gettext('Prüfe die erkannten Buchdaten und übernimm sie.'));
                });
            }).catch(function (error) {
                if (current !== run) return;
                setStatus(error.message || gettext('Der Vergleich mit den Bibliothekskatalogen hat nicht geklappt. Die Angaben stammen nur vom Foto.'));
            });
        }

        function showFacts(suggestions) {
            const before = facts;
            facts = {};
            factList.textContent = '';
            lines.forEach(function (line) { line.usedFor = ''; });
            suggestions.forEach(function (fact) {
                const input = formInput(fact.field);
                if (fact.field && !input) return;
                const old = before[fact.attribute], filled = input ? input.value.trim() : '';
                const row = document.createElement('div'), id = 'ocrFact-' + fact.attribute;
                row.className = 'ocr-fact';
                const check = document.createElement('input');
                check.type = 'checkbox';
                check.className = 'form-check-input';
                check.checked = old && old.touched ? old.check.checked : Boolean(input) && !filled;
                const label = document.createElement('label');
                label.htmlFor = id;
                label.textContent = fact.label;
                check.setAttribute('aria-label', interpolate(gettext('„%(field)s“ übernehmen'), { field: fact.label }, true));
                const value = document.createElement(fact.value.length > 40 ? 'textarea' : 'input');
                value.className = 'form-control form-control-sm';
                value.id = id;
                value.dir = 'auto';
                value.value = old && old.edited ? old.input.value : fact.value;
                const entry = { fact: fact, input: value, check: check, edited: Boolean(old && old.edited), touched: Boolean(old && old.touched) };
                value.addEventListener('input', function () { entry.edited = entry.touched = check.checked = true; updateApply(); });
                check.addEventListener('change', function () { entry.touched = true; updateApply(); });
                row.append(check, label, value);

                const notes = [];
                if (fact.attribute === 'first_year') notes.push(gettext('Älteste Ausgabe in den Bibliothekskatalogen, bitte prüfen'));
                else if (fact.source === 'catalogue' && fact.read) notes.push(interpolate(gettext('Laut Bibliothekskatalog, gelesen: „%(read)s“'), { read: fact.read }, true));
                else if (fact.source === 'catalogue') notes.push(gettext('Laut Bibliothekskatalog'));
                if (!input) notes.push(gettext('Noch kein Feld in dieser Sammlung, mit Häkchen wird es angelegt'));
                else if (filled && filled !== fact.value) notes.push(interpolate(gettext('Ersetzt: „%(value)s“'), { value: filled }, true));
                if (notes.length) {
                    const note = document.createElement('div');
                    note.className = 'form-text';
                    note.textContent = notes.join('. ');
                    row.appendChild(note);
                }
                factList.appendChild(row);
                facts[fact.attribute] = entry;
                fact.lines.forEach(function (i) { if (lines[i]) lines[i].usedFor = fact.label; });
            });
            lines.forEach(paint);
            factsBox.classList.toggle('d-none', !factList.children.length);
            updateApply();
        }
        // While something is ticked, the dialog ends with taking it over.
        function updateApply() {
            const chosen = Object.keys(facts).some(function (key) { return facts[key].check.checked; });
            applyBtn.disabled = !chosen;
            applyBtn.classList.toggle('d-none', !chosen);
            $('ocrDone').classList.toggle('d-none', chosen || mode !== 'form');
        }

        // New fields: created on the server, then taken over from a fresh copy
        // of this page, so that nothing already typed in is lost.
        function createFields(chosen) {
            const missing = chosen.filter(function (entry) { return !entry.fact.field; });
            if (!missing.length) return Promise.resolve();
            return post(fieldsUrl, { attributes: missing.map(function (e) { return e.fact.attribute; }) }).then(function (answer) {
                missing.forEach(function (entry) { entry.fact.field = answer.fields[entry.fact.attribute] || ''; });
                return fetch(window.location.href, { credentials: 'same-origin' });
            }).then(function (response) { return response.text(); }).then(function (html) {
                const fresh = new DOMParser().parseFromString(html, 'text/html');
                const grid = itemForm.querySelector('.field-grid');
                missing.forEach(function (entry) {
                    if (formInput(entry.fact.field)) return;
                    const source = fresh.querySelector('#itemForm .field-grid [name="' + CSS.escape(entry.fact.field) + '"]');
                    const wrapper = source && source.closest('.field-grid > *');
                    if (!wrapper) return;
                    const before = wrapper.previousElementSibling && wrapper.previousElementSibling.querySelector('[name]');
                    const place = before && formInput(before.name);
                    if (place) place.closest('.field-grid > *').after(document.importNode(wrapper, true));
                    else grid.appendChild(document.importNode(wrapper, true));
                });
            });
        }
        applyBtn.addEventListener('click', function () {
            const chosen = Object.keys(facts).map(function (key) { return facts[key]; })
                .filter(function (entry) { return entry.check.checked && entry.input.value.trim(); });
            applyBtn.disabled = true;
            createFields(chosen).then(function () {
                let first = null;
                chosen.forEach(function (entry) {
                    const input = formInput(entry.fact.field);
                    if (!input || !setValue(input, entry.input.value.trim())) return;
                    first = first || input;
                });
                if (!first) { updateApply(); return; }
                taken = true;
                modalEl.addEventListener('hidden.bs.modal', function () { first.scrollIntoView({ block: 'center' }); }, { once: true });
                modal.hide();
            }).catch(function (error) {
                updateApply();
                showError(error.message || gettext('Die Felder konnten nicht angelegt werden.'));
            });
        });

        // --- Lines on the picture --------------------------------------------
        function drawLines() {
            linesBox.textContent = '';
            lines.forEach(function (line) {
                const el = document.createElement('button');
                el.type = 'button';
                el.className = 'ocr-line';
                el.title = line.text;
                el.setAttribute('aria-label', line.text);
                el.style.left = 100 * line.box.x0 / canvas.width + '%';
                el.style.top = 100 * line.box.y0 / canvas.height + '%';
                el.style.width = 100 * (line.box.x1 - line.box.x0) / canvas.width + '%';
                el.style.height = 100 * (line.box.y1 - line.box.y0) / canvas.height + '%';
                el.addEventListener('click', function () {
                    line.on = !line.on;
                    if (line.on) pickSmallWords(lines.indexOf(line));
                    lines.forEach(paint);
                    updateText();
                });
                line.el = el;
                paint(line);
                linesBox.appendChild(el);
            });
        }
        function pickSmallWords(index) {
            [-1, 1].forEach(function (step) {
                let i = index + step;
                while (lines[i] && !lines[i].on && SMALL_WORDS.test(lines[i].text)) i += step;
                if (!lines[i] || !lines[i].on) return;
                for (i -= step; i !== index; i -= step) lines[i].on = true;
            });
        }
        function paint(line) {
            line.el.classList.toggle('on', line.on);
            line.el.classList.toggle('used', Boolean(line.usedFor));
            line.el.setAttribute('aria-pressed', String(line.on));
            if (line.usedFor) line.el.dataset.usedFor = line.usedFor;
        }
        function updateText() {
            textBox.value = joinLines(lines.filter(function (l) { return l.on; }).map(function (l) { return l.text; }));
            updateButtons();
        }
        function updateButtons() {
            const empty = !textBox.value.trim();
            searchBtn.disabled = empty;
            // Next to "use selected" there is only room when it can be used.
            searchBtn.classList.toggle('d-none', mode === 'form' && (empty || !autofillInput));
            $('ocrFieldButtons').querySelectorAll('button').forEach(function (btn) { btn.disabled = empty; });
        }
        textBox.addEventListener('input', updateButtons);

        // --- Marking an area by dragging -------------------------------------
        let dragStart = null;
        function areaMode(on) {
            stage.classList.toggle('marking', on);
            areaBtn.classList.toggle('active', on);
            areaBtn.setAttribute('aria-pressed', String(on));
            frame.classList.add('d-none');
            dragStart = null;
            if (on) setStatus(gettext('Ziehe einen Rahmen um den Text.'));
        }
        function stagePoint(event) {
            const rect = canvas.getBoundingClientRect();
            return {
                x: Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
                y: Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)),
            };
        }
        function dragBox(event) {
            const p = stagePoint(event);
            return { x: Math.min(p.x, dragStart.x), y: Math.min(p.y, dragStart.y),
                     w: Math.abs(p.x - dragStart.x), h: Math.abs(p.y - dragStart.y) };
        }
        areaBtn.addEventListener('click', function () { areaMode(!stage.classList.contains('marking')); });
        stage.addEventListener('pointerdown', function (event) {
            if (!stage.classList.contains('marking')) return;
            event.preventDefault();
            stage.setPointerCapture(event.pointerId);
            dragStart = stagePoint(event);
        });
        stage.addEventListener('pointermove', function (event) {
            if (!dragStart) return;
            const box = dragBox(event);
            frame.classList.remove('d-none');
            frame.style.left = 100 * box.x + '%';
            frame.style.top = 100 * box.y + '%';
            frame.style.width = 100 * box.w + '%';
            frame.style.height = 100 * box.h + '%';
        });
        stage.addEventListener('pointercancel', function () { dragStart = null; frame.classList.add('d-none'); });
        stage.addEventListener('pointerup', function (event) {
            if (!dragStart) return;
            const box = dragBox(event);
            const area = {
                left: Math.round(box.x * canvas.width), top: Math.round(box.y * canvas.height),
                width: Math.round(box.w * canvas.width), height: Math.round(box.h * canvas.height),
            };
            if (area.width < 20 || area.height < 12) { dragStart = null; return; }
            areaMode(false);
            recognise(area);
        });

        // --- Picture ---------------------------------------------------------
        function show(source, width, height, turned) {
            const scale = Math.min(1, MAX_SIDE / Math.max(width, height));
            const w = Math.round(width * scale), h = Math.round(height * scale);
            const next = document.createElement('canvas');
            next.width = turned ? h : w;
            next.height = turned ? w : h;
            const ctx = next.getContext('2d');
            if (turned) { ctx.translate(h, 0); ctx.rotate(Math.PI / 2); }
            ctx.drawImage(source, 0, 0, w, h);
            canvas.width = next.width; canvas.height = next.height;
            canvas.getContext('2d').drawImage(next, 0, 0);
            flat = window.CmsPage.flatten(greyOf(canvas), canvas.width, canvas.height);
            prepared = canvasOf(flat, canvas.width, canvas.height);
            lines = [];
            showFacts([]);
            facts = {};
            drawLines();
            updateText();
            detected = '';
            showLanguage();
            areaMode(false);
            stopCamera();
            $('ocrStart').classList.add('d-none');
            $('ocrWork').classList.remove('d-none');
            $('ocrFooter').classList.remove('d-none');
            recognise();
        }
        function useFile(input) {
            const file = input.files[0];
            input.value = '';
            if (!file) return;
            showError('');
            const url = URL.createObjectURL(file);
            const img = new Image();  // an <img> applies the camera's rotation
            img.onload = function () {
                show(img, img.naturalWidth, img.naturalHeight);
                URL.revokeObjectURL(url);
            };
            img.onerror = function () {
                URL.revokeObjectURL(url);
                showError(gettext('Dieses Bild kann der Browser nicht öffnen. Verwende bitte JPG oder PNG.'));
            };
            img.src = url;
        }
        function restart() {
            run++;
            stopCamera();
            showError('');
            $('ocrStart').classList.remove('d-none');
            $('ocrWork').classList.add('d-none');
            $('ocrFooter').classList.add('d-none');
        }

        // Phones: the camera app takes the sharpest pictures. Elsewhere the
        // webcam picture is shown here; the button then takes the photo.
        const isTouch = window.matchMedia('(pointer: coarse)').matches;
        const hasWebcam = Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
        if (!isTouch && !hasWebcam) $('ocrCamera').classList.add('d-none');
        function stopCamera() {
            if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
            stream = null;
            video.srcObject = null;
            video.classList.add('d-none');
            $('ocrIntro').classList.remove('d-none');
        }
        $('ocrCamera').addEventListener('click', function () {
            if (isTouch) { $('ocrCameraFile').click(); return; }
            if (stream) {
                if (video.videoWidth) show(video, video.videoWidth, video.videoHeight);
                return;
            }
            showError('');
            navigator.mediaDevices.getUserMedia({
                video: { facingMode: 'environment', width: { ideal: 2560 }, height: { ideal: 1440 } }, audio: false,
            }).then(function (s) {
                if (!modalEl.classList.contains('show')) { s.getTracks().forEach(function (t) { t.stop(); }); return; }
                stream = s;
                video.srcObject = s;
                video.classList.remove('d-none');
                $('ocrIntro').classList.add('d-none');
            }).catch(function () {
                showError(gettext('Keine Kamera verfügbar. Du kannst stattdessen ein Bild auswählen.'));
            });
        });
        $('ocrChoose').addEventListener('click', function () { $('ocrFile').click(); });
        $('ocrCameraFile').addEventListener('change', function () { useFile(this); });
        $('ocrFile').addEventListener('change', function () { useFile(this); });
        $('ocrAgain').addEventListener('click', restart);
        $('ocrRotate').addEventListener('click', function () { show(canvas, canvas.width, canvas.height, true); });

        // Another language: read the whole page again.
        languageBox.addEventListener('change', function () {
            lines = [];
            showFacts([]);
            facts = {};
            drawLines();
            updateText();
            areaMode(false);
            recognise();
        });

        // --- Using the text --------------------------------------------------
        const imageInput = itemForm && itemForm.querySelector('input[type="file"][data-capture="image"]');

        // false: a number field and no number in the text
        function setValue(input, value) {
            if (input.type === 'number') {
                const number = value.match(/\b\d{4}\b/) || value.match(/\d+/);
                if (!number) return false;
                value = number[0];
            } else if (input.maxLength > 0) {
                value = value.slice(0, input.maxLength);
            }
            input.value = value;
            input.dispatchEvent(new Event('change', { bubbles: true }));
            return true;
        }

        function fillField(input, label, button) {
            let value = textBox.value.trim();
            if (input.tagName === 'TEXTAREA' && input.value.trim()) value = input.value.trim() + '\n' + value;
            if (!setValue(input, value)) {
                setStatus(interpolate(gettext('Für „%(field)s“ wird eine Zahl gebraucht.'), { field: label }, true));
                return;
            }
            value = input.value;
            // The choice made by hand counts, not the suggestion.
            Object.keys(facts).forEach(function (key) {
                if (facts[key].fact.field === input.name) { facts[key].check.checked = false; facts[key].touched = true; }
            });
            updateApply();
            lines.forEach(function (line) {
                if (!line.on) return;
                line.on = false;
                line.usedFor = label;
                paint(line);
            });
            taken = true;
            updateText();
            button.classList.add('done');
            setStatus('✓ ' + label + ': ' + value);
        }

        function buildFieldButtons() {
            const box = $('ocrFieldButtons');
            box.textContent = '';
            itemForm.querySelectorAll('.field-grid input, .field-grid textarea').forEach(function (input) {
                if (input.tagName === 'INPUT' && ['text', 'number'].indexOf(input.type) === -1) return;
                const labelEl = input.id && itemForm.querySelector('label[for="' + input.id + '"]');
                if (!labelEl || input.disabled || input.readOnly) return;
                const label = labelEl.textContent.replace('*', '').trim();
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'btn btn-sm btn-outline-primary ocr-field';
                button.textContent = label;
                button.addEventListener('click', function () { fillField(input, label, button); });
                box.appendChild(button);
            });
            $('ocrFields').classList.toggle('d-none', !box.children.length);
        }

        // Hand the photo to the item's image field, as if it had been chosen there.
        function keepPhoto() {
            if (mode !== 'form' || !taken || !imageInput || !$('ocrKeep').checked || !window.DataTransfer) return;
            const scale = Math.min(1, 1600 / Math.max(canvas.width, canvas.height));
            const copy = document.createElement('canvas');
            copy.width = Math.round(canvas.width * scale);
            copy.height = Math.round(canvas.height * scale);
            copy.getContext('2d').drawImage(canvas, 0, 0, copy.width, copy.height);
            copy.toBlob(function (blob) {
                if (!blob) return;
                const files = new DataTransfer();
                files.items.add(new File([blob], 'titelseite.jpg', { type: 'image/jpeg' }));
                imageInput.files = files.files;
                imageInput.dispatchEvent(new Event('change', { bubbles: true }));
            }, 'image/jpeg', 0.9);
        }

        searchBtn.addEventListener('click', function () {
            const text = textBox.value.trim().replace(/\s+/g, ' ');
            if (!text) return;
            taken = true;
            modal.hide();
            if (mode === 'form') {
                autofillInput.value = text;
                autofillInput.dispatchEvent(new CustomEvent('cms:scanned', { bubbles: true, detail: text }));
                autofillInput.scrollIntoView({ block: 'center' });
            } else {
                target.value = text;
                target.form.requestSubmit ? target.form.requestSubmit() : target.form.submit();
            }
        });
        $('ocrDone').addEventListener('click', function () { modal.hide(); });

        triggers.forEach(function (trigger) {
            trigger.addEventListener('click', function () {
                mode = trigger.dataset.ocr;
                titlePageUrl = trigger.dataset.titlePageUrl || '';
                fieldsUrl = trigger.dataset.fieldsUrl || '';
                target = trigger.dataset.ocrTarget ? document.querySelector(trigger.dataset.ocrTarget) : null;
                taken = false;
                $('ocrFields').classList.add('d-none');
                if (mode === 'form') buildFieldButtons();
                updateButtons();
                searchBtn.classList.toggle('btn-primary', mode === 'search');
                searchBtn.classList.toggle('btn-outline-primary', mode !== 'search');
                $('ocrDone').classList.toggle('d-none', mode !== 'form');
                $('ocrKeepBox').classList.toggle('d-none', mode !== 'form' || !imageInput);
                if (imageInput) {
                    // Never replace a picture without being asked to.
                    const stored = imageInput.closest('.mb-3').querySelector('a[href]');
                    $('ocrKeep').checked = !imageInput.files.length && !stored;
                }
                modal.show();
                getWorker(window.CmsLanguage.SETS[languageBox.value || 'de'].models).catch(function () { /* shown when a photo is read */ });
            });
        });
        modalEl.addEventListener('hidden.bs.modal', function () {
            keepPhoto();
            restart();
        });
    });
})();
