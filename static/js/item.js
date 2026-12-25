// Item page: lending dialog and photo upload.
(function () {
    const borrower = document.getElementById('lendBorrower');
    if (borrower) {
        const contact = document.getElementById('lendContact');
        document.getElementById('lendModal').addEventListener('shown.bs.modal', function () { borrower.focus(); });
        // Somebody known: bring back their contact details for the agreement.
        borrower.addEventListener('change', function () {
            const known = Array.from(document.querySelectorAll('#borrowers option'))
                .find(function (o) { return o.value === borrower.value; });
            if (known && !contact.value) contact.value = known.getAttribute('data-contact') || '';
        });
    }
    // Choosing photos is enough; no second tap on "Hinzufügen" needed.
    document.querySelectorAll('form[data-autosubmit] input[type="file"]').forEach(function (input) {
        input.addEventListener('change', function () { if (input.files.length) input.form.requestSubmit(); });
    });
})();
