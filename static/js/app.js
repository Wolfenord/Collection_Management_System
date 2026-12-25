// Small site-wide helpers.
document.addEventListener('DOMContentLoaded', function () {
    // Translations from Django's JavaScriptCatalog (loaded in base.html);
    // identity fallback keeps everything working without the catalogue.
    const gettext = window.gettext || function (s) { return s; };

    // Light/dark theme toggle. The initial theme is applied inline in <head>
    // (see base.html) to avoid a flash; here we wire the toggle button and keep
    // the choice in localStorage.
    (function () {
        const root = document.documentElement;
        const toggle = document.getElementById('themeToggle');

        function syncIcon() {
            const icon = document.querySelector('[data-theme-icon]');
            if (!icon) return;
            const dark = root.getAttribute('data-bs-theme') === 'dark';
            icon.className = dark ? 'bi bi-sun' : 'bi bi-moon-stars';
        }
        syncIcon();

        if (toggle) {
            toggle.addEventListener('click', function () {
                const next = root.getAttribute('data-bs-theme') === 'dark' ? 'light' : 'dark';
                root.setAttribute('data-bs-theme', next);
                try { localStorage.setItem('cmsTheme', next); } catch (e) { /* ignore */ }
                syncIcon();
            });
        }
    })();

    // CSP-safe confirmation dialogs: <form data-confirm="Frage?"> (inline
    // onsubmit handlers are blocked by the Content-Security-Policy).
    document.querySelectorAll('form[data-confirm]').forEach(function (f) {
        f.addEventListener('submit', function (e) {
            if (!window.confirm(f.getAttribute('data-confirm'))) e.preventDefault();
        });
    });

    // Uploads can take a while on a phone: show progress and ignore double taps.
    // (Runs after the handlers above, so a declined confirmation is respected.)
    document.addEventListener('submit', function (e) {
        const form = e.target;
        if (e.defaultPrevented || form.method !== 'post') return;
        if (form.dataset.sending) { e.preventDefault(); return; }
        form.dataset.sending = '1';
        const button = e.submitter;
        if (button && button.classList.contains('btn')) {
            const spinner = document.createElement('span');
            spinner.className = 'spinner-border spinner-border-sm me-1';
            spinner.setAttribute('data-sending', '');
            button.prepend(spinner);
        }
    });
    // Coming back with the browser's back button restores the page as it was.
    window.addEventListener('pageshow', function (e) {
        if (!e.persisted) return;
        document.querySelectorAll('form[data-sending]').forEach(function (f) { delete f.dataset.sending; });
        document.querySelectorAll('span[data-sending]').forEach(function (s) { s.remove(); });
    });

    // "/" jumps to the search field, as long as nobody is typing.
    document.addEventListener('keydown', function (e) {
        const search = document.getElementById('globalSearch');
        if (e.key !== '/' || !search || !search.offsetParent || e.ctrlKey || e.metaKey || e.altKey) return;
        if (e.target.closest('input, textarea, select, [contenteditable]')) return;
        e.preventDefault();
        search.focus();
    });

    // The service worker keeps visited pages for offline use. Signing out
    // removes them, so the next person on this device cannot open them.
    const logout = document.getElementById('logoutForm');
    if (logout && window.caches) {
        logout.addEventListener('submit', function () {
            caches.keys().then(function (keys) { keys.forEach(function (k) { caches.delete(k); }); });
        });
    }

    // Copy-to-clipboard buttons: <button data-copy="https://…">
    document.querySelectorAll('[data-copy]').forEach(function (btn) {
        btn.addEventListener('click', function () {
            const text = btn.getAttribute('data-copy');
            navigator.clipboard.writeText(text).then(function () {
                // A toast, because the button may sit in a menu that just closed.
                const toast = document.createElement('div');
                toast.className = 'copy-toast';
                toast.setAttribute('role', 'status');
                toast.textContent = gettext('Kopiert!');
                document.body.appendChild(toast);
                setTimeout(function () { toast.remove(); }, 1800);
            });
        });
    });

    // Enable Bootstrap tooltips (used for help "?" hints).
    if (window.bootstrap) {
        document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
            new window.bootstrap.Tooltip(el);
        });
    }

    // Guided tour (Intro.js). Driven by data-intro / data-step attributes.
    function startTour() {
        if (!window.introJs) return;
        window.introJs().setOptions({
            nextLabel: gettext('Weiter'), prevLabel: gettext('Zurück'), doneLabel: gettext('Fertig'),
            skipLabel: '✕', tooltipClass: 'cms-tour',
            // Phones: scroll so the TOOLTIP is visible, not just the
            // highlighted element — otherwise the text can sit off-screen.
            scrollTo: 'tooltip',
            scrollToElement: true,
            positionPrecedence: ['bottom', 'top', 'right', 'left'],
            disableInteraction: true,
        }).start();
    }

    const tourBtn = document.getElementById('startTour');
    if (tourBtn) {
        tourBtn.addEventListener('click', function (e) {
            e.preventDefault();
            startTour();
        });
    }

    // Auto-start the tour once per page type for first-time visitors.
    const auto = document.querySelector('[data-tour-auto]');
    if (auto && window.introJs && document.querySelector('[data-intro]')) {
        const key = 'cmsTourSeen_' + auto.getAttribute('data-tour-auto');
        try {
            if (!localStorage.getItem(key)) {
                localStorage.setItem(key, '1');
                startTour();
            }
        } catch (err) { /* localStorage unavailable: skip auto-start */ }
    }
});

// PWA: register the service worker (served from the root scope at /sw.js).
if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
        navigator.serviceWorker.register('/sw.js').catch(function () { /* offline support only */ });
    });
}
