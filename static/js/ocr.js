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
// it is only loaded when the dialog is opened. "frak2021" reads old prints in
// Fraktur and Antiqua, "deu" modern type; together they cover both.
(function () {
    const gettext = window.gettext || function (s) { return s; };
    const interpolate = window.interpolate || function (fmt, obj) {
        return fmt.replace(/%\((\w+)\)s/g, function (m, k) { return String(obj[k]); });
    };
    const LANGUAGES = ['frak2021', 'deu'];
    const MAX_SIDE = 2200;       // px; enough for small print, bearable on phones
    const PAGE = '3';            // Tesseract page segmentation: whole page
    const BLOCK = '6';           //   … and one block of text (marked area)

    const MARGIN = 40;           // white border around a marked area
    // Title pages put small words on a line of their own; picking the lines
    // around them picks them as well.
    const SMALL_WORDS = /^(der|die|das|des|dem|den|und|oder|in|im|mit|zu|zur|zum|für|the|of|and|de|la|et)$/i;

    // Letters of old prints -> modern ones (same rules as text_match.py).
    function clean(text) {
        return text.replace(/ſ/g, 's').replace(/ꝛ/g, 'r').replace(/⸗/g, '-')
            .replace(/\u0364/g, '\u0308').normalize('NFC').replace(/[\u0300-\u036f]/g, '')
            .replace(/[ \t]+/g, ' ').trim();
    }

    // Lines -> one text; a word divided at the line end is joined again.
    function joinLines(lines) {
        return lines.join('\n')
            .replace(/([^\W\d_]|[äöüß])-\n(?!(?:und|oder|u)\b)(?=[a-zäöüß])/g, '$1')
            .replace(/\s*\n\s*/g, ' ')
            .replace(/^[^\p{L}\p{N}„“"»(]+/u, '')
            .replace(/[\s,;:=–—-]+$/, '').replace(/([^\W\d_]{4})\.$/, '$1');
    }

    // Grey picture with an even, white background: every pixel is divided by
    // the paper brightness around it, which removes shadows and yellowing.
    function flatten(source) {
        const w = source.width, h = source.height, STEP = 8;
        const sw = Math.max(1, Math.ceil(w / STEP)), sh = Math.max(1, Math.ceil(h / STEP));
        const small = document.createElement('canvas');
        small.width = sw; small.height = sh;
        const sctx = small.getContext('2d', { willReadFrequently: true });
        sctx.drawImage(source, 0, 0, sw, sh);
        const spx = sctx.getImageData(0, 0, sw, sh);
        let paper = new Float32Array(sw * sh);
        for (let i = 0; i < paper.length; i++) {
            paper[i] = 0.3 * spx.data[4 * i] + 0.59 * spx.data[4 * i + 1] + 0.11 * spx.data[4 * i + 2];
        }
        function filter(src, radius, horizontal, brightest) {
            const out = new Float32Array(src.length);
            for (let y = 0; y < sh; y++) {
                for (let x = 0; x < sw; x++) {
                    let sum = 0, max = 0, n = 0;
                    for (let d = -radius; d <= radius; d++) {
                        const xx = horizontal ? x + d : x, yy = horizontal ? y : y + d;
                        if (xx < 0 || yy < 0 || xx >= sw || yy >= sh) continue;
                        const v = src[yy * sw + xx];
                        sum += v; n++;
                        if (v > max) max = v;
                    }
                    out[y * sw + x] = brightest ? max : sum / n;
                }
            }
            return out;
        }
        [[4, true], [6, false], [6, false]].forEach(function (pass) {
            paper = filter(filter(paper, pass[0], true, pass[1]), pass[0], false, pass[1]);
        });
        for (let i = 0; i < paper.length; i++) {
            spx.data[4 * i] = spx.data[4 * i + 1] = spx.data[4 * i + 2] = paper[i];
            spx.data[4 * i + 3] = 255;
        }
        sctx.putImageData(spx, 0, 0);

        const canvas = document.createElement('canvas');
        canvas.width = w; canvas.height = h;
        const ctx = canvas.getContext('2d', { willReadFrequently: true });
        ctx.imageSmoothingEnabled = true;
        ctx.drawImage(small, 0, 0, w, h);
        const light = ctx.getImageData(0, 0, w, h).data;
        ctx.drawImage(source, 0, 0);
        const px = ctx.getImageData(0, 0, w, h);
        for (let i = 0; i < px.data.length; i += 4) {
            const grey = 0.3 * px.data[i] + 0.59 * px.data[i + 1] + 0.11 * px.data[i + 2];
            px.data[i] = px.data[i + 1] = px.data[i + 2] = 235 * grey / Math.max(12, light[i]);
        }
        ctx.putImageData(px, 0, 0);
        return canvas;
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
        const itemForm = $('itemForm');
        const autofillInput = $('autofillSearchInput');

        let mode = 'search', target = null;
        let lines = [];        // {text, box: {x0,y0,x1,y1}, on, el, usedFor}
        let prepared = null;   // flattened canvas the text is read from
        let workerPromise = null, stream = null;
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
        function getWorker() {
            if (!workerPromise) {
                const absolute = function (path) { return new URL(path, window.location.href).href; };
                workerPromise = loadLibrary().then(function () {
                    return window.Tesseract.createWorker(LANGUAGES, 1, {
                        workerPath: absolute(modalEl.dataset.worker),
                        corePath: absolute(modalEl.dataset.core),
                        langPath: absolute(modalEl.dataset.langPath),
                        workerBlobURL: false,
                        gzip: false,
                        cacheMethod: 'none',  // the service worker already caches /static/
                        errorHandler: function () { /* reported by the rejected promise */ },
                    });
                });
                workerPromise.catch(function () { workerPromise = null; });  // retry next time
            }
            return workerPromise;
        }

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

        function recognise(area) {
            const current = ++run;
            const dx = area ? area.left - MARGIN : 0, dy = area ? area.top - MARGIN : 0;
            showError('');
            setStatus(gettext('Text wird gelesen … (beim ersten Mal dauert es etwas länger)'), true);
            return getWorker().then(function (worker) {
                return worker.setParameters({ tessedit_pageseg_mode: area ? BLOCK : PAGE }).then(function () {
                    return worker.recognize(area ? cutOut(area) : prepared, {}, { blocks: true, text: false });
                });
            }).then(function (result) {
                if (current !== run) return;
                const found = [];
                (result.data.blocks || []).forEach(function (block) {
                    block.paragraphs.forEach(function (paragraph) {
                        paragraph.lines.forEach(function (line) {
                            const text = clean(line.text);
                            // Ornaments and stains come out as a few odd characters. In
                            // a marked area there is text, however hard it is to read.
                            const letters = (text.match(/[\p{L}\p{N}]/gu) || []).length;
                            if (letters < 2 || letters < text.length * 0.5 || (!area && line.confidence < 20)) return;
                            found.push({ text: text, on: Boolean(area), box: {
                                x0: line.bbox.x0 + dx, x1: line.bbox.x1 + dx,
                                y0: line.bbox.y0 + dy, y1: line.bbox.y1 + dy,
                            } });
                        });
                    });
                });
                if (area) {
                    lines = lines.filter(function (line) {
                        const x = (line.box.x0 + line.box.x1) / 2, y = (line.box.y0 + line.box.y1) / 2;
                        return !found.length || x < area.left || x > area.left + area.width ||
                            y < area.top || y > area.top + area.height;
                    });
                }
                lines = lines.concat(found).sort(function (a, b) { return a.box.y0 - b.box.y0; });
                drawLines();
                updateText();
                setStatus(found.length
                    ? gettext('Tippe die Zeilen an, die du brauchst.')
                    : gettext('Hier wurde kein Text erkannt. Ziehe mit „Bereich lesen“ einen Rahmen um den Text oder mache ein neues Foto.'));
            }).catch(function () {
                if (current !== run) return;
                setStatus('');
                showError(gettext('Die Texterkennung konnte nicht geladen werden. Prüfe die Verbindung oder verwende einen aktuellen Browser.'));
            });
        }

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
            prepared = flatten(canvas);
            lines = [];
            drawLines();
            updateText();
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

        // --- Using the text --------------------------------------------------
        const imageInput = itemForm && itemForm.querySelector('input[type="file"][data-capture="image"]');

        function fillField(input, label, button) {
            let value = textBox.value.trim();
            if (input.type === 'number') {
                const number = value.match(/\b\d{4}\b/) || value.match(/\d+/);
                if (!number) {
                    setStatus(interpolate(gettext('Für „%(field)s“ wird eine Zahl gebraucht.'), { field: label }, true));
                    return;
                }
                value = number[0];
            } else if (input.tagName === 'TEXTAREA') {
                if (input.value.trim()) value = input.value.trim() + '\n' + value;
            } else if (input.maxLength > 0) {
                value = value.slice(0, input.maxLength);
            }
            input.value = value;
            input.dispatchEvent(new Event('change', { bubbles: true }));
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
                target = trigger.dataset.ocrTarget ? document.querySelector(trigger.dataset.ocrTarget) : null;
                taken = false;
                $('ocrFields').classList.add('d-none');
                if (mode === 'form') buildFieldButtons();
                searchBtn.classList.toggle('d-none', mode === 'form' && !autofillInput);
                $('ocrDone').classList.toggle('d-none', mode !== 'form');
                $('ocrKeepBox').classList.toggle('d-none', mode !== 'form' || !imageInput);
                if (imageInput) {
                    // Never replace a picture without being asked to.
                    const stored = imageInput.closest('.mb-3').querySelector('a[href]');
                    $('ocrKeep').checked = !imageInput.files.length && !stored;
                }
                modal.show();
                getWorker().catch(function () { /* shown when a photo is read */ });
            });
        });
        modalEl.addEventListener('hidden.bs.modal', function () {
            keepPhoto();
            restart();
        });
    });
})();
