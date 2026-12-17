// Drawing tools for the cards: cut-paper shapes and text that always fits.
export const INK = "#0A1D37", PAPER = "#EEF7F5", CORAL = "#FF7052", SAND = "#FFC857",
  TEAL = "#0A6C78", BLUE = "#93D7DB", LILAC = "#CDB8F5";

const DISPLAY = '"Londrina Solid", "Schibsted Grotesk", system-ui, sans-serif';
const BODY = '"Schibsted Grotesk", system-ui, sans-serif';
export const FONTS = ['900 100px "Londrina Solid"', '400 100px "Londrina Solid"',
  '400 30px "Schibsted Grotesk"', '700 30px "Schibsted Grotesk"'];

const letters = new Intl.Segmenter(undefined, { granularity: "grapheme" });
const clamp = (n) => Math.min(1, Math.max(0, n));

export class Paint {
  // moment runs from 0 to 1 as the card appears. 1 is the finished card.
  constructor(context, width, height, moment = 1) {
    Object.assign(this, { c: context, W: width, H: height, moment });
    this.square = height < 1500;
    this.m = 84;
  }

  // How far along the nth piece is. Pieces follow one another and slow down as they land.
  step(n) { return 1 - (1 - clamp(this.moment * 2.2 - n * 0.14)) ** 3; }

  fill(color) { this.c.fillStyle = color; this.c.fillRect(0, 0, this.W, this.H); }

  path(points) {
    this.c.beginPath();
    points.forEach(([x, y], i) => (i ? this.c.lineTo(x, y) : this.c.moveTo(x, y)));
    this.c.closePath();
  }
  shape(points, color) { this.path(points); this.c.fillStyle = color; this.c.fill(); }

  // A rectangle as scissors would cut it. seed picks which way it leans.
  cut(x, y, w, h, seed = 0, lean = Math.min(w, h) * 0.05) {
    const off = (n) => (((Math.sin((seed + 1) * 12.9 + n * 78.2) * 43758.5) % 1) * lean);
    return [[x + off(1), y + off(2)], [x + w + off(3), y + off(4)],
      [x + w + off(5), y + h + off(6)], [x + off(7), y + h + off(8)]];
  }

  // The sea from y down: pointed crests and round troughs, as scissors would cut them.
  // drift slides the crests sideways.
  wave(y, color, { crest = 150, deep = crest * 0.24, drift = 0, to = this.H } = {}) {
    const { c, W } = this;
    c.beginPath();
    c.moveTo(-crest * 2, to);
    let x = -crest * (2 - (((drift % 1) + 1) % 1));
    c.lineTo(x, y);
    for (let i = 0; x < W + crest; i++) {
      const wide = crest * (1 + 0.12 * Math.sin(i * 2.3 + crest)), lift = deep * 0.22 * Math.sin(i * 1.7);
      c.quadraticCurveTo(x + wide * 0.45, y + deep * 2, x + wide, y + lift);
      x += wide;
    }
    c.lineTo(x, to);
    c.closePath();
    c.fillStyle = color;
    c.fill();
  }

  // A fin with its base on y, its tip leaning right. h is the height of the tip.
  fin(x, y, w, h, color) {
    const { c } = this;
    c.beginPath();
    c.moveTo(x, y);
    c.quadraticCurveTo(x + w * 0.3, y - h * 0.82, x + w * 0.94, y - h);
    c.quadraticCurveTo(x + w * 0.7, y - h * 0.45, x + w, y);
    c.closePath();
    c.fillStyle = color;
    c.fill();
  }

  // A jellyfish. (x, y) is the middle of the bell's lower edge and r is half its width.
  jellyfish(x, y, r, bell, arms, { length = 2.2, lean = 0 } = {}) {
    const { c } = this;
    c.save();
    c.translate(x, y);
    c.rotate(lean);
    for (let i = 0; i < 5; i++) {
      const from = (i - 2) * r * 0.36, tall = r * length * (i % 2 ? 0.78 : 1), left = [], right = [];
      for (let j = 0; j <= 14; j++) {
        const along = j / 14, half = r * 0.085 * (1 - along * 0.85);
        const sway = Math.sin(along * 7 + i * 1.3) * r * 0.13 * along + from * along * 0.25;
        left.push([from + sway - half, along * tall - r * 0.1]);
        right.unshift([from + sway + half, along * tall - r * 0.1]);
      }
      this.shape([...left, ...right], i % 2 ? bell : arms);
    }
    c.beginPath();
    c.moveTo(-r, 0);
    c.bezierCurveTo(-r * 1.02, -r * 1.36, r * 0.94, -r * 1.42, r, 0);
    for (let i = 0; i < 5; i++) {
      c.quadraticCurveTo(r - (i + 0.5) * r * 0.4, r * 0.26, r - (i + 1) * r * 0.4, 0);
    }
    c.closePath();
    c.fillStyle = bell;
    c.fill();
    c.restore();
  }

  // Bubbles, cut a little unevenly. Each is [x, y, radius].
  bubbles(all, color) {
    for (const [x, y, r] of all) {
      this.shape(Array.from({ length: 9 }, (_, i) => {
        const angle = i / 9 * 2 * Math.PI, far = r * (1 + 0.09 * Math.sin(i * 4 + x));
        return [x + far * Math.cos(angle), y + far * Math.sin(angle)];
      }), color);
    }
  }

  // A poster in a cut shape, or a plain shape with the title's first letter.
  poster(image, title, x, y, w, h, seed, color, letter = INK) {
    const points = this.cut(x, y, w, h, seed);
    this.shape(points, color);
    if (!image) {
      const first = [...letters.segment(title || "?")][0].segment.toUpperCase();
      this.text(first, x + w / 2, y + h * 0.66, { size: h * 0.46, color: letter, align: "center" });
      return;
    }
    this.c.save();
    this.path(points);
    this.c.clip();
    const pad = Math.min(w, h) * 0.06;
    const scale = Math.max((w + pad * 2) / image.width, (h + pad * 2) / image.height);
    this.c.drawImage(image, x + w / 2 - image.width * scale / 2, y + h / 2 - image.height * scale / 2,
      image.width * scale, image.height * scale);
    this.c.restore();
  }

  font(size, { body = false, weight = body ? 400 : 900 } = {}) {
    this.c.font = `${weight} ${Math.round(size)}px ${body ? BODY : DISPLAY}`;
  }
  width(text, size, style) { this.font(size, style); return this.c.measureText(text).width; }

  text(text, x, y, { size, color = INK, align = "left", max, min = size * 0.7, ...style }) {
    if (max) ({ text, size } = this.fit(text, max, size, min, style));
    this.font(size, style);
    this.c.fillStyle = color;
    this.c.textAlign = align;
    this.c.fillText(text, x, y);
    return this.c.measureText(text).width;
  }

  // Shrinks the text to fit, then shortens it.
  fit(text, max, size, min, style) {
    const full = this.width(text, size, style);
    if (full <= max) return { text, size };
    const smaller = Math.max(min, Math.floor(size * max / full));
    if (this.width(text, smaller, style) <= max) return { text, size: smaller };
    const parts = [...letters.segment(text)].map((s) => s.segment);
    while (parts.length > 1 && this.width(parts.join("").trimEnd() + "…", smaller, style) > max) parts.pop();
    return { text: parts.join("").trimEnd() + "…", size: smaller };
  }

  // Breaks text into at most `lines` lines. Returns the y below the last one.
  paragraph(text, x, y, { size, max, lines = 3, leading = 1.04, ...style }) {
    const words = text.split(/\s+/), out = [""];
    for (const word of words) {
      const longer = (out.at(-1) + " " + word).trim();
      if (!out.at(-1) || out.length === lines || this.width(longer, size, style) <= max) {
        out[out.length - 1] = longer;
      } else out.push(word);
    }
    for (const line of out) { this.text(line, x, y, { size, max, ...style }); y += size * leading; }
    return y;
  }

  headline(text, color = INK) {
    const size = this.square ? 96 : 138;
    return this.paragraph(text, this.m, this.square ? 150 : 250,
      { size, color, max: this.W - this.m * 2, lines: 3 }) - size;
  }

  // The small print at the bottom of every card.
  foot(note, color = INK) {
    const y = this.H - (this.square ? 56 : 84);
    const mark = this.text("Fin-ale", this.W - this.m, y, { size: 46, color, align: "right" });
    if (note) {
      this.text(note, this.m, y, { size: 30, color, body: true, max: this.W - this.m * 2 - mark - 40, min: 24 });
    }
  }
  get floor() { return this.H - (this.square ? 130 : 190); }
}
