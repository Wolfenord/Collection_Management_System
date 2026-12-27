// Camera scanning for inputs marked with data-scan ("isbn" | "barcode") and for
// the scan-to-find button (#scanFind, data-find-url): scanning an item label /
// ISBN there navigates to the find view, which opens the matching item.
// Uses html5-qrcode (loaded where needed). Inputs still work manually
// if the library or a camera is unavailable.
(function () {
    // Translations from Django's JavaScriptCatalog (loaded in base.html).
    const gettext = window.gettext || function (s) { return s; };

    document.addEventListener('DOMContentLoaded', function () {
        const inputs = document.querySelectorAll('input[data-scan]');
        const findBtn = document.getElementById('scanFind');
        const scanPage = document.getElementById('scanPage');
        if ((!inputs.length && !findBtn && !scanPage) || !window.Html5Qrcode) return;

        const modalEl = document.getElementById('scanModal');
        const modal = window.bootstrap && modalEl ? new window.bootstrap.Modal(modalEl) : null;
        const errorBox = document.getElementById('scanError');
        const F = window.Html5QrcodeSupportedFormats;
        let scanner = null;
        let starting = Promise.resolve();
        let targetInput = null;
        let findUrl = null;

        if (findBtn) {
            findBtn.addEventListener('click', function () {
                targetInput = null;
                findUrl = findBtn.getAttribute('data-find-url');
                if (modal) modal.show();
            });
        }

        function formatsFor(kind) {
            if (kind === 'isbn') return [F.EAN_13, F.EAN_8];
            return [F.CODE_128, F.CODE_39, F.EAN_13, F.EAN_8, F.UPC_A, F.UPC_E, F.QR_CODE];
        }

        // Wrap each input in a Bootstrap input-group and add the camera button.
        inputs.forEach(function (input) {
            // Reuse an existing input group (search bar with its own button).
            let group = input.closest('.input-group');
            if (!group) {
                group = document.createElement('div');
                group.className = 'input-group';
                input.parentNode.insertBefore(group, input);
                group.appendChild(input);
            }

            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn btn-outline-secondary';
            btn.title = gettext('Mit Kamera scannen');
            btn.setAttribute('aria-label', btn.title);
            btn.innerHTML = '<i class="bi bi-upc-scan"></i>';
            btn.addEventListener('click', function () {
                targetInput = input;
                findUrl = null;
                if (modal) modal.show();
            });
            input.after(btn);
        });

        let decoded = false;
        function onDecode(text) {
            if (findUrl) {
                if (decoded) return;  // the camera keeps reading while the page loads
                decoded = true;
                window.location.href = findUrl + '?code=' + encodeURIComponent(text);
                return;
            }
            if (targetInput) {
                targetInput.value = text;
                // Notify listeners (e.g. lookup.js auto-fill) that a code was scanned.
                targetInput.dispatchEvent(new Event('change', { bubbles: true }));
                targetInput.dispatchEvent(new CustomEvent('cms:scanned', { bubbles: true, detail: text }));
            }
            if (modal) modal.hide();
        }

        // Let the device manage the camera: we ask for the rear-facing camera
        // (facingMode "environment") and otherwise leave lens choice, zoom and
        // exposure to the platform's own logic — like the phone's native camera
        // app. The only nudge is enabling continuous autofocus where the browser
        // exposes it (some phones otherwise lock focus and never sharpen on a
        // close barcode). Fully automatic lens switching (wide↔macro by distance)
        // is an OS feature not available to web pages, so it can't be replicated
        // here. Everything below is best-effort and feature-detected.
        function enableAutofocus(video) {
            const stream = video && video.srcObject;
            const track = stream && stream.getVideoTracks && stream.getVideoTracks()[0];
            if (!track || !track.getCapabilities || !track.applyConstraints) return;
            const caps = track.getCapabilities();
            if (caps.focusMode && caps.focusMode.indexOf('continuous') !== -1) {
                track.applyConstraints({ advanced: [{ focusMode: 'continuous' }] })
                    .catch(function () { /* best effort */ });
            }
        }

        // The frame grows with the preview, so a barcode that fills the picture
        // still fits inside it (the library needs at least 50 px).
        function scanBox(width, height) {
            return {
                width: Math.max(50, Math.floor(width * 0.85)),
                height: Math.max(50, Math.floor(height * 0.6)),
            };
        }

        function start() {
            errorBox.classList.add('d-none');
            scanner = new window.Html5Qrcode('scanRegion', {
                formatsToSupport: formatsFor(targetInput && targetInput.getAttribute('data-scan')),
            });
            // Hand camera selection to the browser/OS via facingMode instead of
            // pinning a deviceId or forcing a zoom, so the device decides.
            starting = scanner.start(
                { facingMode: 'environment' },
                { fps: 10, qrbox: scanBox },
                onDecode,
                function () {}
            ).then(function () {
                enableAutofocus(document.querySelector('#scanRegion video'));
            }).catch(function (err) {
                const blocked = /NotAllowed|Permission/i.test(String(err && err.name) + String(err));
                errorBox.textContent = (blocked
                    ? gettext('Der Kamerazugriff ist blockiert. Erlaube ihn in den Browser-Einstellungen für diese Seite.')
                    : gettext('Auf diesem Gerät wurde keine nutzbare Kamera gefunden.')) + ' ' +
                    gettext('Du kannst den Code auch eintippen.');
                errorBox.classList.remove('d-none');
            });
        }

        function stop() {
            if (scanner) {
                const running = scanner;
                // stop() throws while the camera is still starting.
                starting.then(function () { return running.stop(); })
                    .then(function () { running.clear(); }).catch(function () {});
                scanner = null;
            }
        }

        // Dedicated scan page: the camera runs in the page itself.
        if (scanPage) {
            findUrl = scanPage.getAttribute('data-find-url');
            const again = document.getElementById('scanAgain');
            again.addEventListener('click', function () {
                again.classList.add('d-none');
                start();
            });
            if (scanPage.hasAttribute('data-autostart')) start();
            // Only one of them can use the camera: "Text aus Foto" takes over.
            const ocrModal = document.getElementById('ocrModal');
            if (ocrModal) {
                ocrModal.addEventListener('show.bs.modal', function () {
                    stop();
                    again.classList.remove('d-none');
                });
            }
        }

        if (modalEl) {
            modalEl.addEventListener('shown.bs.modal', start);
            modalEl.addEventListener('hidden.bs.modal', stop);
        }
    });
})();
