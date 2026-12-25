// New collection: suggest the template's name until the user types their own.
(function () {
    const name = document.getElementById('id_name');
    const options = document.querySelectorAll('[data-preset-name]');
    if (!name || !options.length) return;
    let suggested = '';
    options.forEach(function (option) {
        option.addEventListener('change', function () {
            if (name.value && name.value !== suggested) return;
            suggested = option.getAttribute('data-preset-name');
            name.value = suggested;
        });
    });
})();
