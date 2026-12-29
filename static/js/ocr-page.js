// Finds the lines of text on the photo of a title page and copies them to a
// clean sheet: straight, equally tall, without the table around the book.
//
// Tesseract reads running text well, but title pages badly: letters of very
// different size, s p a c e d words, ornaments, a slightly turned page. The
// clean sheet has none of these difficulties. Used by ocr.js.
//
//   CmsPage.flatten(grey, w, h)      even, white background (Uint8Array)
//   CmsPage.findLines(flat, w, h)    [{x0,y0,x1,y1, height, slope, parts}]
//   CmsPage.narrow(ls)               the lines in tall narrow letters
//   CmsPage.compose(flat, w, h, ls, letter, wider)
//       {data, width, height, rows: [{y0,y1,line}]}; letter = height of a capital
//   CmsPage.fuse(ls, sheets, page)   [{text, confidence, height, box}]
(function () {
    const INK = 0.42;           // share of the full darkness that counts as ink
    const GRAIN = 1;             // times the grain of the paper is no ink yet
    const LEAST = 28;            // smallest darkness (of 235) that counts as ink
    const WORD = 0.16;           // of the height of a capital: least space between words
    const CLEAR = 3;             // times the space between letters is one between words
    const FAINT = 1.25;          // times the limit is the least darkness of a letter
    const NARROW = 0.42;         // width of a letter (of its height) below which it is narrow
    const SHEET_MARGIN = 30;    // px, white border of the sheet
    const ROW_GAP = 34;         // px, between two lines on the sheet

    // One pass of a sliding window (brightest value or mean) over rows or columns.
    function smooth(src, w, h, radius, horizontal, brightest) {
        const out = new Float32Array(src.length);
        for (let y = 0; y < h; y++) {
            for (let x = 0; x < w; x++) {
                let sum = 0, max = 0, n = 0;
                const at = horizontal ? x : y, end = horizontal ? w : h;
                for (let p = Math.max(0, at - radius); p <= Math.min(end - 1, at + radius); p++) {
                    const v = horizontal ? src[y * w + p] : src[p * w + x];
                    sum += v; n++;
                    if (v > max) max = v;
                }
                out[y * w + x] = brightest ? max : sum / n;
            }
        }
        return out;
    }

    // Divide every pixel by the brightness of the paper around it. This
    // removes shadows and yellowing.
    function flatten(grey, w, h) {
        const STEP = 8, sw = Math.ceil(w / STEP), sh = Math.ceil(h / STEP);
        let paper = new Float32Array(sw * sh);
        for (let sy = 0; sy < sh; sy++) {
            for (let sx = 0; sx < sw; sx++) {
                let sum = 0, n = 0;
                for (let y = sy * STEP; y < Math.min(h, (sy + 1) * STEP); y++) {
                    for (let x = sx * STEP; x < Math.min(w, (sx + 1) * STEP); x++) { sum += grey[y * w + x]; n++; }
                }
                paper[sy * sw + sx] = sum / n;
            }
        }
        [[4, true], [6, false], [6, false]].forEach(function (pass) {
            paper = smooth(smooth(paper, sw, sh, pass[0], true, pass[1]), sw, sh, pass[0], false, pass[1]);
        });
        const out = new Uint8Array(w * h);
        for (let y = 0; y < h; y++) {
            const fy = Math.min(sh - 1, Math.max(0, (y + 0.5) / STEP - 0.5)), y0 = Math.floor(fy);
            const y1 = Math.min(sh - 1, y0 + 1), ty = fy - y0;
            for (let x = 0; x < w; x++) {
                const fx = Math.min(sw - 1, Math.max(0, (x + 0.5) / STEP - 0.5)), x0 = Math.floor(fx);
                const x1 = Math.min(sw - 1, x0 + 1), tx = fx - x0;
                const light = (paper[y0 * sw + x0] * (1 - tx) + paper[y0 * sw + x1] * tx) * (1 - ty) +
                    (paper[y1 * sw + x0] * (1 - tx) + paper[y1 * sw + x1] * tx) * ty;
                out[y * w + x] = Math.min(255, 235 * grey[y * w + x] / Math.max(12, light));
            }
        }
        return out;
    }

    function blur3(src, w, h) {
        const out = new Uint8Array(src);
        for (let y = 1; y < h - 1; y++) {
            for (let x = 1; x < w - 1; x++) {
                const i = y * w + x;
                out[i] = (4 * src[i] + 2 * (src[i - 1] + src[i + 1] + src[i - w] + src[i + w]) +
                    src[i - w - 1] + src[i - w + 1] + src[i + w - 1] + src[i + w + 1]) >> 4;
            }
        }
        return out;
    }

    // Limit between ink and paper for every pixel. Faint and blurred print
    // counts as ink where nothing darker is near; the grain of the paper and
    // of the picture does not.
    function inkLimits(img, w, h) {
        const STEP = 8, sw = Math.ceil(w / STEP), sh = Math.ceil(h / STEP);
        const hist = new Float64Array(256);
        for (let i = 0; i < img.length; i++) hist[img[i]]++;
        let paper = 0, count = 0;
        while (paper < 255 && (count += hist[paper]) < 0.6 * img.length) paper++;
        let ink = new Float32Array(sw * sh), least = new Float32Array(sw * sh);
        const range = new Uint8Array(sw * sh);
        for (let sy = 0; sy < sh; sy++) {
            for (let sx = 0; sx < sw; sx++) {
                let min = 255, max = 0;
                for (let y = sy * STEP; y < Math.min(h, (sy + 1) * STEP); y++) {
                    for (let x = sx * STEP; x < Math.min(w, (sx + 1) * STEP); x++) {
                        const v = img[y * w + x];
                        if (v < min) min = v;
                        if (v > max) max = v;
                    }
                }
                ink[sy * sw + sx] = Math.max(0, paper - min);
                range[sy * sw + sx] = max - min;
            }
        }
        // Grain: how much the emptier quarter of the surroundings varies.
        const TILE = 16;
        for (let ty = 0; ty < sh; ty += TILE) {
            for (let tx = 0; tx < sw; tx += TILE) {
                const values = [];
                for (let y = ty; y < Math.min(sh, ty + TILE); y++) {
                    for (let x = tx; x < Math.min(sw, tx + TILE); x++) values.push(range[y * sw + x]);
                }
                values.sort(function (a, b) { return a - b; });
                const grain = GRAIN * values[values.length >> 2];
                for (let y = ty; y < Math.min(sh, ty + TILE); y++) {
                    for (let x = tx; x < Math.min(sw, tx + TILE); x++) least[y * sw + x] = Math.max(LEAST, grain);
                }
            }
        }
        least = smooth(smooth(least, sw, sh, TILE >> 1, true, false), sw, sh, TILE >> 1, false, false);
        const radius = Math.max(2, Math.round(Math.max(w, h) / 500));
        ink = smooth(smooth(ink, sw, sh, radius, true, true), sw, sh, radius, false, true);
        ink = smooth(smooth(ink, sw, sh, radius, true, false), sw, sh, radius, false, false);
        const limits = new Uint8Array(w * h);
        for (let y = 0; y < h; y++) {
            for (let x = 0; x < w; x++) {
                const cell = Math.floor(y / STEP) * sw + Math.floor(x / STEP);
                limits[y * w + x] = paper - Math.max(least[cell], INK * ink[cell]);
            }
        }
        return limits;
    }

    // Connected dark areas: letters, but also ornaments, rules and dirt.
    function components(img, w, h, limit) {
        const label = new Int32Array(w * h), stack = [], parts = [];
        for (let start = 0; start < img.length; start++) {
            if (label[start] || img[start] >= limit[start]) continue;
            const id = parts.length + 1;
            const c = { id: id, x0: w, y0: h, x1: 0, y1: 0, area: 0, dark: 0, limit: 0 };
            label[start] = id;
            stack.push(start);
            while (stack.length) {
                const i = stack.pop(), x = i % w, y = (i - x) / w;
                c.area++;
                c.limit += 235 - limit[i];
                c.dark = Math.max(c.dark, 235 - img[i]);
                if (x < c.x0) c.x0 = x;
                if (x > c.x1) c.x1 = x;
                if (y < c.y0) c.y0 = y;
                if (y > c.y1) c.y1 = y;
                for (let dy = -1; dy <= 1; dy++) {
                    for (let dx = -1; dx <= 1; dx++) {
                        const xx = x + dx, yy = y + dy, j = yy * w + xx;
                        if (xx < 0 || yy < 0 || xx >= w || yy >= h || label[j] || img[j] >= limit[j]) continue;
                        label[j] = id;
                        stack.push(j);
                    }
                }
            }
            c.limit /= c.area;
            c.w = c.x1 - c.x0 + 1; c.h = c.y1 - c.y0 + 1;
            c.cx = (c.x0 + c.x1) / 2; c.cy = (c.y0 + c.y1) / 2;
            parts.push(c);
        }
        return { label: label, parts: parts };
    }

    // How far the page is turned (as a slope): with the right angle the
    // letters of a line lie at the same height.
    function pageSlope(letters, h) {
        let best = -1, slope = 0;
        for (let deg = -10; deg <= 10; deg += 0.25) {
            const t = Math.tan(deg * Math.PI / 180), rows = new Float64Array(Math.ceil(h * 1.6 / 4));
            letters.forEach(function (c) {
                const row = Math.floor((c.y1 - t * c.cx + 0.3 * h) / 4);
                if (row >= 0 && row < rows.length) rows[row] += Math.min(c.w, 3 * c.h);
            });
            let score = 0;
            for (let i = 1; i < rows.length; i++) score += (rows[i] + rows[i - 1]) * (rows[i] + rows[i - 1]);
            score *= 1 - Math.abs(deg) / 100;
            if (score > best) { best = score; slope = t; }
        }
        return slope;
    }

    function median(values) {
        const v = values.slice().sort(function (a, b) { return a - b; });
        return v.length ? v[v.length >> 1] : 0;
    }

    function findLines(flat, w, h) {
        const img = blur3(flat, w, h), limit = inkLimits(img, w, h);
        const found = components(img, w, h, limit), side = Math.max(w, h);
        const minHeight = Math.max(6, side / 300), maxHeight = side / 9;
        const letters = [], small = [];
        found.parts.forEach(function (c) {
            if (c.x0 <= 1 || c.y0 <= 1 || c.x1 >= w - 2 || c.y1 >= h - 2) return;  // cut off, table
            if (c.h > maxHeight || c.w > w / 2 || c.w > 14 * c.h) return;           // picture, rule
            if (c.dark < FAINT * c.limit && c.limit < 90) return;                   // grain
            if (c.h >= minHeight && c.area >= 0.12 * c.w * c.h) letters.push(c);
            else if (c.area >= 5) small.push(c);
        });
        if (letters.length < 3) return [];
        const slope = pageSlope(letters, h);
        letters.forEach(function (c) { c.v = c.cy - slope * c.cx; });
        letters.sort(function (a, b) { return a.x0 - b.x0; });

        // Chain every letter to the next one on its right.
        // The side of a frame, the edge of the book or a crease ends the line.
        const between = function (x0, x1, y, high, t) {
            if (x1 - x0 < 2) return false;
            for (let step = -2; step <= 2; step++) {
                let hit = false;
                for (let x = Math.round(x0) + 1; x < x1 && !hit; x++) {
                    const row = Math.round(y + t * (x - x0) + step * high / 5);
                    const c = row >= 0 && row < h && found.parts[found.label[row * w + x] - 1];
                    hit = Boolean(c) && c.h > maxHeight && c.h > 2.5 * high;
                }
                if (!hit) return false;
            }
            return true;
        };
        const group = letters.map(function (_, i) { return i; });
        const root = function (i) { while (group[i] !== i) i = group[i] = group[group[i]]; return i; };
        letters.forEach(function (a, i) {
            let next = -1, distance = Infinity;
            for (let j = i + 1; j < letters.length; j++) {
                const b = letters[j], tall = Math.max(a.h, b.h), low = Math.min(a.h, b.h);
                const gap = b.x0 - a.x1;
                if (b.x0 - a.x0 > a.w + 3 * maxHeight) break;
                if (gap > 2.6 * tall || tall > 3.2 * low) continue;
                const overlap = Math.min(a.v + a.h / 2, b.v + b.h / 2) - Math.max(a.v - a.h / 2, b.v - b.h / 2);
                if (overlap < 0.5 * low) continue;
                const d = Math.max(0, gap) + Math.abs(a.v - b.v);
                if (d < distance) { distance = d; next = j; }
            }
            if (next >= 0 && !between(a.x1, letters[next].x0, a.cy, Math.max(a.h, letters[next].h), slope)) group[root(next)] = root(i);
        });
        const lines = {};
        letters.forEach(function (c, i) { (lines[root(i)] = lines[root(i)] || []).push(c); });
        let result = Object.keys(lines).map(function (key) { return measure(lines[key], slope); });

        // Two pieces of the same line (a wide gap, a stain in between).
        result.sort(function (a, b) { return b.parts.length - a.parts.length; });
        for (let i = 0; i < result.length; i++) {
            for (let j = i + 1; j < result.length; j++) {
                const a = result[i], b = result[j];
                const gap = Math.max(a.x0, b.x0) - Math.min(a.x1, b.x1), mid = (b.x0 + b.x1) / 2;
                const off = Math.abs((b.y0 + b.y1) / 2 - (a.base + a.slope * mid));
                const ratio = b.height / a.height;
                const inside = gap < 0 && ratio < 1 && off < 0.6 * a.height;   // broken letters
                if (inside || gap < 3.5 * a.height && off < 0.35 * a.height && ratio < 1.8 && ratio > 0.55) {
                    const left = a.x0 < b.x0 ? a : b, right = left === a ? b : a;
                    if (between(left.x1, right.x0, a.base + a.slope * left.x1, a.height, a.slope)) continue;
                    result[i] = measure(a.parts.concat(b.parts), slope);
                    result.splice(j, 1);
                    j = i;
                }
            }
        }
        // A thin stroke before or after the text that does not stand on the
        // line is a crease, a rule or the shadow of an edge, not a letter.
        const stray = function (line, c) {
            const off = Math.abs(c.cy - line.slope * c.cx - line.base);
            return c.w < 0.16 * c.h && (c.h > 1.5 * line.height || off > 0.28 * line.height);
        };
        result = result.map(function (line) {
            const parts = line.parts.slice();
            while (parts.length > 2 && stray(line, parts[0])) parts.shift();
            while (parts.length > 2 && stray(line, parts[parts.length - 1])) parts.pop();
            return parts.length < line.parts.length ? measure(parts, slope) : line;
        });
        // Dots, commas and accents belong to the line they lie in.
        small.forEach(function (c) {
            result.some(function (line) {
                const v = c.cy - line.base - line.slope * c.cx;
                if (c.x0 < line.x0 - line.height || c.x1 > line.x1 + line.height || Math.abs(v) > 0.8 * line.height) return false;
                line.marks.push(c);
                return true;
            });
        });
        result = result.filter(function (line) {
            const wide = line.x1 - line.x0;
            return line.parts.length >= 2 && wide > 1.2 * line.height || wide > 3 * line.height;
        });
        result.sort(function (a, b) { return (a.base + a.slope * w / 2) - (b.base + b.slope * w / 2); });
        result.forEach(function (line, i) { line.label = found.label; line.index = i; });
        return result;
    }

    // Height, direction and frame of a line made of these letters.
    function measure(parts, pageSlope) {
        parts = parts.slice().sort(function (a, b) { return a.x0 - b.x0; });
        const heights = parts.map(function (c) { return c.h; }).sort(function (a, b) { return a - b; });
        const height = heights[Math.min(heights.length - 1, Math.floor(heights.length * 0.8))];
        const line = { parts: parts, marks: [], height: height, slope: pageSlope,
            x0: Infinity, y0: Infinity, x1: 0, y1: 0 };
        parts.forEach(function (c) {
            line.x0 = Math.min(line.x0, c.x0); line.x1 = Math.max(line.x1, c.x1);
            line.y0 = Math.min(line.y0, c.y0); line.y1 = Math.max(line.y1, c.y1);
        });
        // Each line has its own direction: photos are taken at an angle.
        if (parts.length >= 5 && line.x1 - line.x0 > 5 * height) {
            const slopes = [];
            parts.forEach(function (a, i) {
                parts.slice(i + 1).forEach(function (b) {
                    if (b.cx - a.cx > 0.4 * (line.x1 - line.x0)) slopes.push((b.y1 - a.y1) / (b.cx - a.cx));
                });
            });
            const own = median(slopes);
            if (slopes.length && Math.abs(own - pageSlope) < 0.07) line.slope = own;
        }
        line.base = median(parts.map(function (c) { return c.cy - line.slope * c.cx; }));
        return line;
    }

    // Smallest space between two words: the spaces of a line fall into two
    // groups, the few wide ones separate words.
    function wordSpace(gaps, height) {
        const v = gaps.slice().sort(function (a, b) { return a - b; });
        let best = 0, word = 0.3 * height, low = 0;
        const total = v.reduce(function (sum, gap) { return sum + gap; }, 0);
        for (let i = 1; i < v.length; i++) {
            low += v[i - 1];
            const mean = low / i, wide = (total - low) / (v.length - i);
            const score = i * (v.length - i) * (wide - mean) * (wide - mean);
            if (v.length - i > 0.45 * v.length || v[i] < WORD * height || v[i] < 1.4 * v[i - 1] || wide < CLEAR * mean) continue;
            if (score > best) { best = score; word = v[i]; }
        }
        return Math.min(word, 0.4 * height);
    }

    // Stretches of a line to copy, with the space to leave after each. In
    // s p a c e d words the letters are moved together.
    function pieces(line) {
        const columns = [];
        line.parts.concat(line.marks).sort(function (a, b) { return a.x0 - b.x0; }).forEach(function (c) {
            const last = columns[columns.length - 1];
            if (last && c.x0 <= last.x1 + 1) last.x1 = Math.max(last.x1, c.x1);
            else columns.push({ x0: c.x0, x1: c.x1 });
        });
        const gaps = columns.slice(1).map(function (c, i) { return c.x0 - columns[i].x1; });
        const usual = median(gaps), spaced = gaps.length >= 3 && usual > 0.27 * line.height;
        const word = wordSpace(gaps, line.height);
        columns.forEach(function (c, i) {
            const gap = gaps[i] || 0;
            if (spaced) c.gap = (gap > 1.75 * usual ? 0.55 : 0.13) * line.height;
            // Narrow spaces between words are easily overlooked.
            else if (gap >= word) c.gap = Math.min(Math.max(gap, 0.5 * line.height), 1.2 * line.height);
            // Copy the space as well: hairlines are not always found as ink.
            else if (gap) { c.x1 += gap - 1; c.gap = 0; }
            else c.gap = 0;
        });
        return { columns: columns, spaced: spaced };
    }

    // Tall narrow letters are read badly. Such lines get one more sheet with
    // letters of the usual shape: compose(..., narrow(lines), letter, 1.8).
    function narrow(lines) {
        return lines.filter(function (line) {
            const tall = line.parts.filter(function (c) { return c.h > 0.6 * line.height; });
            return line.parts.length >= 6 && median(tall.map(function (c) { return c.w / c.h; })) < NARROW;
        });
    }

    function compose(flat, w, h, lines, letter, wider) {
        const plans = lines.map(function (line) {
            const plan = pieces(line);
            plan.line = line;
            plan.scale = letter / line.height;
            plan.width = (wider || 1) * plan.columns.reduce(function (sum, c) { return sum + (c.x1 - c.x0 + 1 + c.gap) * plan.scale; }, 0);
            const wide = 2400 / plan.width;
            if (wide < 1) { plan.scale *= wide; plan.width *= wide; }
            return plan;
        });
        const width = Math.ceil(plans.reduce(function (m, p) { return Math.max(m, p.width); }, 0)) + 2 * SHEET_MARGIN;
        const row = Math.ceil(1.7 * letter), height = plans.length * (row + ROW_GAP) + 2 * SHEET_MARGIN;
        const out = new Uint8Array(width * height).fill(255), rows = [];

        plans.forEach(function (plan, n) {
            const line = plan.line, top = SHEET_MARGIN + n * (row + ROW_GAP), own = new Set();
            line.parts.concat(line.marks).forEach(function (c) { own.add(c.id); });
            // Darkest ink of this line: faint print is made black.
            let dark = 255;
            const sample = [];
            line.parts.forEach(function (c) {
                for (let y = c.y0; y <= c.y1; y += 2) for (let x = c.x0; x <= c.x1; x += 2) sample.push(flat[y * w + x]);
            });
            sample.sort(function (a, b) { return a - b; });
            dark = Math.min(140, sample[Math.floor(sample.length * 0.08)] || 0);

            const step = 1 / plan.scale, tests = Math.max(1, Math.round(step)), scaleX = plan.scale * (wider || 1);
            let left = SHEET_MARGIN;
            plan.columns.forEach(function (c) {
                const pad = Math.min(3, c.gap / 2), count = Math.ceil((c.x1 - c.x0 + 1 + 2 * pad) * scaleX);
                for (let ox = 0; ox < count; ox++) {
                    const sx = c.x0 - pad + ox / scaleX, target = Math.round(left - pad * scaleX) + ox;
                    if (target < 0 || target >= width) continue;
                    for (let oy = 0; oy < row; oy++) {
                        const sy = line.base + line.slope * sx + (oy - row / 2) * step;
                        let sum = 0, n2 = 0;
                        for (let a = 0; a < tests; a++) {
                            for (let b = 0; b < tests; b++) sum += pixel(sx + a * step / tests, sy + b * step / tests), n2++;
                        }
                        const v = (sum / n2 - dark) * 255 / (222 - dark);
                        const at = (top + oy) * width + target;
                        out[at] = Math.min(out[at], Math.max(0, Math.min(255, v)));
                    }
                }
                left += (c.x1 - c.x0 + 1 + c.gap) * scaleX;
            });
            rows.push({ y0: top, y1: top + row, line: line, index: line.index });

            function pixel(x, y) {
                const x0 = Math.floor(x), y0 = Math.floor(y);
                if (x0 < 0 || y0 < 0 || x0 >= w - 1 || y0 >= h - 1) return 235;
                const i = y0 * w + x0, foreign = line.label[i];
                if (foreign && !own.has(foreign)) return 235;   // the next line, a stamp
                const tx = x - x0, ty = y - y0;
                return (flat[i] * (1 - tx) + flat[i + 1] * tx) * (1 - ty) +
                    (flat[i + w] * (1 - tx) + flat[i + w + 1] * tx) * ty;
            }
        });
        return { data: out, width: width, height: height, rows: rows };
    }

    // One result per line from several readings; for each line the reading the
    // recognition is most certain of wins.
    //   sheets: [{rows, found, doubt}] – sheets of the same lines and what was read
    //   page:   lines read on the photo itself (not on a sheet)
    // found and page: [{text, confidence, box: {x0,y0,x1,y1}}]
    function fuse(lines, sheets, page) {
        function joined(parts) {
            // Hebrew is written from right to left.
            const back = parts.some(function (p) { return /^[^\p{L}]*\p{Script=Hebrew}/u.test(p.text); }) ? -1 : 1;
            parts.sort(function (a, b) { return back * (a.box.x0 - b.box.x0); });
            const length = parts.reduce(function (sum, p) { return sum + p.text.length; }, 0);
            return {
                text: parts.map(function (p) { return p.text; }).join(' '),
                confidence: parts.reduce(function (sum, p) { return sum + p.confidence * p.text.length; }, 0) / Math.max(1, length),
            };
        }
        const middle = function (box) { return (box.y0 + box.y1) / 2; };
        const result = lines.map(function (line) {
            return { text: '', confidence: -1, height: line.height, box: { x0: line.x0, y0: line.y0, x1: line.x1, y1: line.y1 } };
        });
        sheets.forEach(function (sheet) {
            const parts = lines.map(function () { return []; });
            sheet.found.forEach(function (f) {
                let best = 0;
                sheet.rows.forEach(function (row, i) {
                    if (Math.abs(middle(row) - middle(f.box)) < Math.abs(middle(sheet.rows[best]) - middle(f.box))) best = i;
                });
                if (sheet.rows[best]) parts[sheet.rows[best].index].push(f);
            });
            parts.forEach(function (found, i) {
                const reading = joined(found);
                reading.confidence -= sheet.doubt || 0;
                if (found.length && reading.confidence > result[i].confidence) Object.assign(result[i], reading);
            });
        });
        const direct = lines.map(function () { return []; }), extra = [];
        page.forEach(function (f) {
            let best = -1, most = 0, touched = false;
            lines.forEach(function (line, i) {
                const y = Math.min(f.box.y1, line.y1) - Math.max(f.box.y0, line.y0);
                const x = Math.min(f.box.x1, line.x1) - Math.max(f.box.x0, line.x0);
                if (x <= 0 || y <= 0) return;
                touched = true;
                if (y > 0.5 * Math.min(f.box.y1 - f.box.y0, line.y1 - line.y0) && y > most) { most = y; best = i; }
            });
            if (best >= 0) direct[best].push(f);
            else if (!touched && f.confidence > 60) extra.push(f);
        });
        direct.forEach(function (found, i) {
            if (!found.length) return;
            const reading = joined(found), box = result[i].box;
            const width = Math.max.apply(null, found.map(function (f) { return f.box.x1; })) -
                Math.min.apply(null, found.map(function (f) { return f.box.x0; }));
            const share = width / Math.max(1, box.x1 - box.x0);
            if (share > 0.8 && share < 1.3 && reading.confidence > result[i].confidence) Object.assign(result[i], reading);
        });
        extra.forEach(function (f) {
            result.push({ text: f.text, confidence: f.confidence, box: f.box, height: 0.8 * (f.box.y1 - f.box.y0) });
        });
        return result.filter(function (r) { return r.text; });
    }

    window.CmsPage = { flatten: flatten, findLines: findLines, narrow: narrow, compose: compose, fuse: fuse };
})();
