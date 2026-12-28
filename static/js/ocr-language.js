// "Text aus Foto": which language and script a title page is written in, and
// the models (static/vendor/tesseract/lang/) that read it best.
//
// The first reading is always done with the German models. They also make
// enough out of English, French or Latin to tell these by their small words.
// Only when that reading is poor, the page is tried in the other scripts.
(function () {
    // models: read together. extra: read once more with these, where the first
    // reading is unsure (Greek pages often have lines in Latin letters).
    const SETS = {
        de: { models: ['frak2021', 'deu'] },
        en: { models: ['frak2021', 'eng'] },
        fr: { models: ['eng', 'fra'] },
        la: { models: ['eng', 'fra'] },
        ru: { models: ['rus'] },
        el: { models: ['ell', 'grc'], extra: ['eng'], behind: 10 },
        he: { models: ['heb', 'eng'] },
    };
    // One model each to find out the script
    const PROBES = { ru: ['rus'], el: ['ell'], he: ['heb'] };
    const LETTERS = {
        ru: /\p{Script=Cyrillic}/gu, el: /\p{Script=Greek}/gu, he: /\p{Script=Hebrew}/gu, latin: /\p{Script=Latin}/gu,
    };
    const list = function (text) { return new Set(text.split(' ')); };
    const WORDS = {
        de: list('der die das und von des dem den mit für zur zum ein eine einer im in aus auf bei nach sammt nebst oder ' +
            'über durch herausgegeben verlag druck band auflage erster zweiter theil'),
        en: list('the of and by to with a in from for on or being his which printed edition edited translated volume london new'),
        fr: list('le la les de du des et par en un une au aux avec dans sur chez ou pour librairie paris tome edition éditeur'),
        la: list('et de ex in ad cum sive ab apud per quae qui libri liber edidit recensuit editio typis sumptibus auctore opera tomus vol pars'),
    };

    // How much text of a script was read with some certainty
    function strength(found, script) {
        return found.reduce(function (sum, line) {
            const letters = (line.text.match(LETTERS[script]) || []).length;
            return letters > 2 ? sum + Math.max(0, line.confidence - 50) * letters / 100 : sum;
        }, 0);
    }

    // From the reading with the German models -> {language, sure}
    function guess(found) {
        const words = found.map(function (l) { return l.text; }).join(' ').toLowerCase().match(/\p{L}+/gu) || [];
        const count = {};
        Object.keys(WORDS).forEach(function (language) {
            count[language] = words.filter(function (word) { return WORDS[language].has(word); }).length;
        });
        const other = ['en', 'fr', 'la'].reduce(function (a, b) { return count[b] > count[a] ? b : a; });
        const german = !count[other] || (count.de > 0 && count[other] < count.de + 3);
        let length = 0, sum = 0;
        found.forEach(function (line) {
            if (line.text.length < 3) return;
            length += line.text.length;
            sum += line.confidence * line.text.length;
        });
        return {
            language: german ? 'de' : other,
            sure: Math.max(count.de, count[other]) >= 3 && sum / Math.max(1, length) >= 62,
        };
    }

    // readings: {ru: found, el: found, he: found} -> the script, or ''
    function script(found, readings) {
        const latin = strength(found, 'latin');
        let best = '', most = 2;
        Object.keys(readings).forEach(function (language) {
            const value = strength(readings[language], language);
            if (value >= most && value > 0.7 * latin) { most = value; best = language; }
        });
        return best;
    }

    // The Russian model does not know the letter "і" of prints before 1918
    // and guesses: "ИСТОР!Я", "ИСТОРТЯ", "сочинеше".
    function repair(text) {
        if (!/\p{Script=Cyrillic}/u.test(text)) return text;
        return text.replace(/(\p{Ll})Ъ/gu, '$1ъ').replace(/([\p{Script=Cyrillic}])[!|\\1]+(?=[\p{Script=Cyrillic}])/gu, function (all, before) {
            return before + (before === before.toUpperCase() ? 'І' : 'і');
        })
            .replace(/(ИСТОР|ТИПОГРАФ|АКАДЕМ)[ТІ]?(?=[ЯЮИ](?!\p{L}))/gu, '$1І')
            .replace(/([Ии]стор|[Тт]ипограф|[Аа]кадем)[ті]?(?=[яюи](?!\p{L}))/gu, '$1і')
            .replace(/(\p{L}{3}[ЕАИ])(?:Ш|НТ)(?=[ЯЕЮ](?!\p{L}))/gu, '$1НІ')
            .replace(/(\p{L}{3}[еаи])ш(?=[яею](?!\p{L}))/gu, function (all, before) {
                return /(больш|меньш|раньш|дальш)/i.test(all) ? all : before + 'ні';
            });
    }

    window.CmsLanguage = { SETS: SETS, PROBES: PROBES, guess: guess, script: script, repair: repair };
})();
