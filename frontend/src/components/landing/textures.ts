import * as THREE from "three";

/*
 * The landing world's printed and on-screen surfaces, drawn on canvases: a vacancy proposal, resumes, an interview
 * invitation, a video call, a feedback form and an offer letter. Drawn at 2× and repainted once the page font loads.
 */

export const INK = "#1b1030", MUTED = "#6b6480", RULE = "#ebe6f5", VIOLET = "#6d4ee0", LILAC = "#c4b5fd", LAVENDER = "#f1edfd";

type Fill = string | CanvasGradient;
export type Pen = {
  g: CanvasRenderingContext2D;
  text: (value: string, x: number, y: number, size: number, color: string, weight?: number, align?: CanvasTextAlign) => void;
  width: (value: string, size: number, weight?: number) => number;
  wrap: (value: string, x: number, y: number, width: number, size: number, leading: number, color: string, weight?: number) => number;
  box: (x: number, y: number, w: number, h: number, r: number, fill: Fill | null, stroke?: string, line?: number) => void;
  circle: (x: number, y: number, r: number, fill: Fill) => void;
  check: (x: number, y: number, size: number, color: string, line?: number) => void;
  linear: (x0: number, y0: number, x1: number, y1: number, stops: [number, string][]) => CanvasGradient;
  bars: (x: number, y: number, widths: number[], gap: number, height: number, color: string) => void;
};

export class Painter {
  private jobs: (() => void)[] = [];
  private family = "ui-sans-serif, system-ui, sans-serif";

  constructor(private anisotropy: number) { this.read(); }

  private read() {
    const value = getComputedStyle(document.documentElement).getPropertyValue("--font-instrument-sans").trim();
    if (value) this.family = `${value}, ui-sans-serif, system-ui, sans-serif`;
  }

  texture(w: number, h: number, draw: (pen: Pen, w: number, h: number) => void) {
    const scale = 2;
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
    const g = canvas.getContext("2d")!;
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = this.anisotropy;
    const job = () => {
      g.setTransform(scale, 0, 0, scale, 0, 0);
      g.clearRect(0, 0, w, h);
      draw(this.pen(g), w, h);
      texture.needsUpdate = true;
    };
    job();
    this.jobs.push(job);
    return texture;
  }

  repaint() {
    this.read();
    this.jobs.forEach(job => job());
  }

  private pen(g: CanvasRenderingContext2D): Pen {
    const font = (size: number, weight = 400) => `${weight} ${size}px ${this.family}`;
    const path = (x: number, y: number, w: number, h: number, r: number) => {
      g.beginPath();
      g.roundRect(x, y, w, h, Math.min(r, w / 2, h / 2));
    };
    return {
      g,
      text(value, x, y, size, color, weight = 400, align = "left") {
        g.font = font(size, weight); g.fillStyle = color; g.textAlign = align; g.textBaseline = "alphabetic";
        g.fillText(value, x, y);
      },
      width(value, size, weight = 400) { g.font = font(size, weight); return g.measureText(value).width; },
      wrap(value, x, y, width, size, leading, color, weight = 400) {
        g.font = font(size, weight); g.fillStyle = color; g.textAlign = "left";
        let line = "";
        for (const word of value.split(" ")) {
          const next = line ? `${line} ${word}` : word;
          if (g.measureText(next).width > width && line) { g.fillText(line, x, y); y += leading; line = word; } else line = next;
        }
        if (line) { g.fillText(line, x, y); y += leading; }
        return y;
      },
      box(x, y, w, h, r, fill, stroke, line = 1) {
        path(x, y, w, h, r);
        if (fill) { g.fillStyle = fill; g.fill(); }
        if (stroke) { g.strokeStyle = stroke; g.lineWidth = line; g.stroke(); }
      },
      circle(x, y, r, fill) { g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fillStyle = fill; g.fill(); },
      check(x, y, size, color, line = 2) {
        g.beginPath(); g.moveTo(x - size * 0.5, y); g.lineTo(x - size * 0.12, y + size * 0.38); g.lineTo(x + size * 0.55, y - size * 0.4);
        g.strokeStyle = color; g.lineWidth = line; g.lineCap = "round"; g.lineJoin = "round"; g.stroke();
      },
      linear(x0, y0, x1, y1, stops) {
        const gradient = g.createLinearGradient(x0, y0, x1, y1);
        stops.forEach(([at, color]) => gradient.addColorStop(at, color));
        return gradient;
      },
      bars(x, y, widths, gap, height, color) {
        widths.forEach((w, index) => { path(x, y + index * gap, w, height, height / 2); g.fillStyle = color; g.fill(); });
      },
    };
  }
}

const initials = (pen: Pen, x: number, y: number, r: number, letters: string, from: string, to: string) => {
  pen.circle(x, y, r, pen.linear(x - r, y - r, x + r, y + r, [[0, from], [1, to]]));
  pen.text(letters, x, y + r * 0.36, r * 0.95, "#ffffff", 650, "center");
};

/** The brand tile used on printed company documents. */
const brandTile = (pen: Pen, x: number, y: number, size: number) => {
  pen.box(x, y, size, size, size * 0.28, pen.linear(x, y, x + size, y + size, [[0, "#8b5cf6"], [0.5, "#6d28d9"], [1, "#2a1458"]]));
  const { g } = pen;
  const s = size / 32;
  g.save(); g.translate(x, y); g.scale(s, s); g.fillStyle = "rgba(255,255,255,0.55)";
  g.fill(new Path2D("M12.5 9H16.1L19.5 18.15L22.9 9H26.5L21.3 23H17.7Z"));
  g.fillStyle = "#ffffff"; g.fill(new Path2D("M5.5 9H9.1L12.5 18.15L15.9 9H19.5L14.3 23H10.7Z"));
  g.restore();
};

const paper = (pen: Pen, w: number, h: number) => {
  pen.g.fillStyle = "#ffffff"; pen.g.fillRect(0, 0, w, h);
};

export function proposalTexture(p: Painter) {
  return p.texture(510, 660, (pen, w, h) => {
    paper(pen, w, h);
    brandTile(pen, 32, 30, 40);
    pen.text("Vacancy proposal", 86, 50, 22, INK, 650);
    pen.text("Engineering team, Kuala Lumpur", 86, 70, 13, MUTED);
    pen.box(w - 136, 34, 104, 30, 15, LAVENDER);
    pen.check(w - 116, 49, 10, VIOLET, 2.2);
    pen.text("Approved", w - 102, 54, 13, VIOLET, 650);
    pen.box(32, 96, w - 64, 1, 0, RULE);
    const fields: [string, string][] = [["Role", "Senior Backend Engineer"], ["Level", "Senior"], ["Headcount", "1 hire"],
      ["Salary range", "RM 9,000 – 12,000 a month"], ["Hiring manager", "Aisyah Rahman"], ["Opens", "5 Jan 2027"]];
    fields.forEach(([label, value], index) => {
      const x = index % 2 ? 280 : 32, y = 128 + Math.floor(index / 2) * 54;
      pen.text(label, x, y, 11.5, MUTED, 500);
      pen.text(value, x, y + 21, index === 3 ? 13.5 : 15, INK, 600);
    });
    pen.text("Scorecard", 32, 312, 15, INK, 650);
    const skills: [string, number][] = [["System design", 30], ["Backend APIs", 25], ["Cloud infrastructure", 25], ["Collaboration", 20]];
    skills.forEach(([name, weight], index) => {
      const y = 344 + index * 32;
      pen.text(name, 32, y, 13, INK, 500);
      pen.box(230, y - 9, 200, 8, 4, RULE);
      pen.box(230, y - 9, 200 * weight / 30, 8, 4, pen.linear(230, 0, 430, 0, [[0, "#a78bfa"], [1, VIOLET]]));
      pen.text(`${weight}%`, w - 32, y, 12.5, MUTED, 600, "right");
    });
    pen.text("Approvals", 32, 494, 15, INK, 650);
    initials(pen, 46, 524, 14, "AR", "#a78bfa", "#6d28d9");
    pen.text("Proposed by Aisyah Rahman", 70, 522, 13, INK, 500);
    pen.text("2 Jan 2027", 70, 538, 11.5, MUTED);
    initials(pen, 46, 570, 14, "HN", "#f0abfc", "#9333ea");
    pen.text("Approved by Hana, HR", 70, 568, 13, INK, 500);
    pen.text("3 Jan 2027", 70, 584, 11.5, MUTED);
    pen.box(32, 614, w - 64, 1, 0, RULE);
    pen.text("Job description, scorecard and salary range drafted in WeHire", 32, 638, 11.5, MUTED);
  });
}

export function descriptionTexture(p: Painter) {
  return p.texture(510, 660, (pen, w, h) => {
    paper(pen, w, h);
    pen.text("Job description", 32, 52, 21, INK, 650);
    pen.text("Senior Backend Engineer", 32, 74, 13, MUTED);
    pen.box(32, 96, w - 64, 1, 0, RULE);
    const sections: [string, number[]][] = [["About the role", [420, 440, 390, 300]], ["What you'll do", [400, 430, 360, 410, 250]], ["What you bring", [380, 420, 340, 400, 220]]];
    let y = 132;
    sections.forEach(([title, widths]) => {
      pen.text(title, 32, y, 14, INK, 650);
      pen.bars(32, y + 14, widths, 18, 7, "#e4def2");
      y += 40 + widths.length * 18;
    });
  });
}

export function stampTexture(p: Painter) {
  return p.texture(256, 256, (pen) => {
    const { g } = pen;
    g.strokeStyle = "rgba(109,78,224,0.92)";
    g.lineWidth = 9; g.beginPath(); g.arc(128, 128, 112, 0, Math.PI * 2); g.stroke();
    g.lineWidth = 2.5; g.beginPath(); g.arc(128, 128, 96, 0, Math.PI * 2); g.stroke();
    pen.check(128, 82, 34, "rgba(109,78,224,0.92)", 7);
    pen.text("Approved", 128, 146, 38, "rgba(109,78,224,0.95)", 700, "center");
    pen.text("HR, 3 Jan 2027", 128, 178, 17, "rgba(109,78,224,0.85)", 600, "center");
  });
}

/** A small floating fact: a label over a value, on a white rounded chip. */
export function chipTexture(p: Painter, label: string, value: string, width = 300) {
  return p.texture(width, 92, (pen, w, h) => {
    pen.box(2, 2, w - 4, h - 4, 22, "rgba(255,255,255,0.97)", "rgba(196,181,253,0.7)", 2);
    pen.text(label, 24, 36, 14, MUTED, 500);
    pen.text(value, 24, 66, 22, INK, 650);
  });
}

export function resumeTexture(p: Painter) {
  return p.texture(192, 256, (pen, w, h) => {
    paper(pen, w, h);
    initials(pen, 38, 40, 17, "", "#d8cff3", "#b7a8e6");
    pen.bars(66, 28, [96, 58], 18, 9, "#b5a9dc");
    pen.box(20, 72, w - 40, 1.5, 0, RULE);
    pen.bars(20, 86, [140, 124, 150], 16, 6, "#e0daf0");
    // Lines the screening quoted as evidence.
    pen.box(16, 134, 160, 14, 4, "#e6ddff");
    pen.box(16, 134, 3, 14, 1.5, VIOLET);
    pen.box(22, 138, 132, 6, 3, "#a594f0");
    pen.bars(20, 160, [146, 110, 132], 16, 6, "#e0daf0");
    pen.box(16, 206, 140, 14, 4, "#e6ddff");
    pen.box(16, 206, 3, 14, 1.5, VIOLET);
    pen.box(22, 210, 118, 6, 3, "#a594f0");
    pen.bars(20, 232, [120], 16, 6, "#e0daf0");
  });
}

export function evidenceTexture(p: Painter) {
  return p.texture(440, 168, (pen, w, h) => {
    pen.box(2, 2, w - 4, h - 4, 20, "rgba(255,255,255,0.97)", "rgba(196,181,253,0.8)", 2);
    pen.box(22, 20, 232, 26, 13, LAVENDER);
    pen.text("Evidence for Cloud infrastructure", 34, 38, 12.5, VIOLET, 650);
    pen.box(22, 62, 3, 56, 1.5, VIOLET);
    pen.text("“Led the move of 40 services to Kubernetes,", 36, 78, 15, INK, 500);
    pen.text("cutting deploys from 2 hours to 10 minutes.”", 36, 100, 15, INK, 500);
    pen.text("Daniel Tan’s resume, page 1", 36, 142, 12, MUTED);
    pen.text("Score 5 of 5", w - 22, 142, 12, VIOLET, 650, "right");
  });
}

export function plateTexture(p: Painter, score: number, count: number) {
  return p.texture(200, 84, (pen, w, h) => {
    pen.box(2, 2, w - 4, h - 4, 18, "rgba(24,16,46,0.92)", "rgba(196,181,253,0.35)", 2);
    pen.text(`Score ${score}`, w / 2, 40, 22, "#ffffff", 650, "center");
    pen.text(`${count} candidates`, w / 2, 64, 14, LILAC, 500, "center");
  });
}

export function shortlistTexture(p: Painter) {
  return p.texture(320, 84, (pen, w, h) => {
    pen.box(2, 2, w - 4, h - 4, 40, pen.linear(0, 0, w, h, [[0, "#ffe7d9"], [1, "#f6c9b0"]]));
    pen.circle(44, h / 2, 20, "#ffffff");
    pen.check(44, h / 2, 16, "#c2410c", 3);
    pen.text("Top 6 shortlisted", 78, 50, 24, "#3b1d10", 650);
  });
}

const person = (pen: Pen, x: number, y: number, w: number, h: number, name: string, tone: [string, string], speaking = false) => {
  pen.box(x, y, w, h, 12, pen.linear(x, y, x + w, y + h, [[0, tone[0]], [1, tone[1]]]));
  const { g } = pen;
  const cx = x + w / 2, r = Math.min(w, h) * 0.17;
  g.save(); g.beginPath(); g.roundRect(x, y, w, h, 12); g.clip();
  pen.circle(cx, y + h * 0.42, r, "rgba(214,202,255,0.9)");
  g.beginPath(); g.ellipse(cx, y + h * 0.42 + r * 2.9, r * 2.1, r * 1.65, 0, 0, Math.PI * 2); g.fillStyle = "rgba(214,202,255,0.75)"; g.fill();
  g.restore();
  const tag = pen.width(name, 12, 600) + 20;
  pen.box(x + 8, y + h - 30, tag, 22, 11, "rgba(10,6,24,0.55)");
  pen.text(name, x + 18, y + h - 15, 12, "#ffffff", 600);
  if (speaking) pen.box(x + 1.5, y + 1.5, w - 3, h - 3, 11, null, "#a78bfa", 3);
};

export function meetTexture(p: Painter) {
  return p.texture(640, 400, (pen, w, h) => {
    pen.g.fillStyle = "#17112a"; pen.g.fillRect(0, 0, w, h);
    pen.text("Technical interview, Senior Backend Engineer", 18, 28, 13, "#ece6ff", 600);
    pen.text("10:12 AM", w - 18, 28, 13, "#a99fc6", 500, "right");
    person(pen, 16, 42, 412, 296, "Daniel Tan", ["#3b2a6e", "#1f1641"], true);
    person(pen, 440, 42, 184, 94, "Aisyah Rahman", ["#4a2f72", "#251a48"]);
    person(pen, 440, 143, 184, 94, "Marcus Lim", ["#2f2a6e", "#1b1742"]);
    person(pen, 440, 244, 184, 94, "Hana (you)", ["#452a63", "#221639"]);
    // Call controls: microphone, camera, leave.
    const y = 370;
    pen.circle(w / 2 - 58, y, 17, "#342a4f");
    pen.box(w / 2 - 62, y - 10, 8, 14, 4, "#ece6ff");
    pen.g.strokeStyle = "#ece6ff"; pen.g.lineWidth = 2; pen.g.beginPath(); pen.g.arc(w / 2 - 58, y - 1, 8, 0.15 * Math.PI, 0.85 * Math.PI); pen.g.stroke();
    pen.circle(w / 2, y, 17, "#342a4f");
    pen.box(w / 2 - 10, y - 6, 14, 12, 3, "#ece6ff");
    pen.g.beginPath(); pen.g.moveTo(w / 2 + 5, y - 2); pen.g.lineTo(w / 2 + 11, y - 6); pen.g.lineTo(w / 2 + 11, y + 6); pen.g.lineTo(w / 2 + 5, y + 2); pen.g.fillStyle = "#ece6ff"; pen.g.fill();
    pen.box(w / 2 + 36, y - 17, 54, 34, 17, "#e5484d");
    pen.g.strokeStyle = "#ffffff"; pen.g.lineWidth = 3.5; pen.g.lineCap = "round";
    pen.g.beginPath(); pen.g.arc(w / 2 + 63, y + 9, 13, 1.15 * Math.PI, 1.85 * Math.PI); pen.g.stroke();
    pen.text("Joined from the WeHire invite", 18, y + 5, 12, "#a99fc6", 500);
    pen.text("4 in call", w - 18, y + 5, 12, "#a99fc6", 500, "right");
  });
}

export function keyboardTexture(p: Painter) {
  return p.texture(480, 320, (pen, w, h) => {
    pen.g.fillStyle = "#cfc9dc"; pen.g.fillRect(0, 0, w, h);
    pen.box(22, 16, w - 44, 172, 10, "#bdb6cd");
    for (let row = 0; row < 5; row++) for (let col = 0; col < 13; col++) pen.box(30 + col * 32.6, 24 + row * 32, 28, 27, 4, "#2b2638");
    pen.box(150, 198, 180, 104, 10, "#c4bdd3", "#b3abc4", 1.5);
  });
}

export function emailTexture(p: Painter) {
  return p.texture(460, 344, (pen, w, h) => {
    pen.box(2, 2, w - 4, h - 4, 22, "#ffffff", "rgba(196,181,253,0.7)", 2);
    initials(pen, 44, 46, 18, "H", "#a78bfa", "#6d28d9");
    pen.text("Hana Rahman, HR", 72, 42, 14.5, INK, 650);
    pen.text("to Daniel Tan", 72, 60, 12.5, MUTED);
    pen.text("9:02 AM", w - 24, 42, 12.5, MUTED, 500, "right");
    pen.text("Technical interview: Senior Backend Engineer", 24, 100, 16.5, INK, 650);
    pen.wrap("Hi Daniel, you're invited to a technical interview with our engineering team. The details are below.", 24, 126, w - 48, 13, 19, MUTED);
    pen.box(24, 178, w - 48, 84, 16, "#f6f3fe", "#e4dcfb", 1.5);
    pen.box(38, 192, 50, 56, 10, "#ffffff", "#e4dcfb", 1.5);
    pen.box(38, 192, 50, 16, 8, VIOLET);
    pen.text("Jan", 63, 204, 10.5, "#ffffff", 650, "center");
    pen.text("12", 63, 238, 22, INK, 650, "center");
    pen.text("Tue 12 Jan 2027, 10:00 – 11:00 AM", 102, 214, 13.5, INK, 600);
    pen.text("Google Meet, calendar invite attached", 102, 236, 12.5, MUTED);
    pen.box(24, 278, 210, 40, 20, pen.linear(24, 0, 234, 0, [[0, "#7c5cf0"], [1, VIOLET]]));
    pen.text("Join with Google Meet", 129, 303, 14, "#ffffff", 650, "center");
    pen.text("Sent from Hana's Gmail", w - 24, 303, 11.5, MUTED, 500, "right");
  });
}

export function calendarTexture(p: Painter) {
  return p.texture(200, 220, (pen, w, h) => {
    pen.box(0, 0, w, h, 26, "#ffffff");
    pen.box(0, 0, w, 58, 26, VIOLET);
    pen.box(0, 30, w, 28, 0, VIOLET);
    pen.text("Jan", w / 2, 40, 24, "#ffffff", 650, "center");
    pen.text("12", w / 2, 146, 84, INK, 650, "center");
    pen.text("Tuesday", w / 2, 190, 18, MUTED, 500, "center");
  });
}

export function envelopeTexture(p: Painter) {
  return p.texture(168, 116, (pen, w, h) => {
    pen.box(2, 2, w - 4, h - 4, 12, "#ffffff", "rgba(167,139,250,0.9)", 2);
    pen.g.strokeStyle = "#8b5cf6"; pen.g.lineWidth = 3; pen.g.lineJoin = "round";
    pen.g.beginPath(); pen.g.moveTo(10, 12); pen.g.lineTo(w / 2, h * 0.58); pen.g.lineTo(w - 10, 12); pen.g.stroke();
  });
}

export function feedbackTexture(p: Painter) {
  return p.texture(480, 600, (pen, w, h) => {
    pen.g.fillStyle = "#faf8ff"; pen.g.fillRect(0, 0, w, h);
    pen.text("Interview feedback", 28, 52, 22, INK, 650);
    pen.text("Daniel Tan, technical interview", 28, 76, 13.5, MUTED);
    pen.box(w - 128, 34, 100, 28, 14, LAVENDER);
    pen.text("Submitted", w - 78, 53, 12.5, VIOLET, 650, "center");
    pen.box(28, 98, w - 56, 1, 0, RULE);
    const rows: [string, number, string][] = [["Technical depth", 4, "Strong"], ["System design", 3, "Good"], ["Communication", 4, "Strong"], ["Problem solving", 3, "Good"]];
    rows.forEach(([label, rating, word], index) => {
      const y = 136 + index * 52;
      pen.text(label, 28, y, 14.5, INK, 600);
      pen.text(word, 28, y + 20, 12, MUTED);
      for (let dot = 0; dot < 4; dot++) pen.circle(300 + dot * 34, y - 2, 11, dot < rating ? VIOLET : "#e7e1f6");
    });
    pen.text("Recommendation", 28, 360, 14.5, INK, 600);
    pen.box(28, 374, 120, 34, 17, pen.linear(28, 0, 148, 0, [[0, "#7c5cf0"], [1, VIOLET]]));
    pen.text("Yes, hire", 88, 396, 14, "#ffffff", 650, "center");
    pen.text("Summary", 28, 444, 14.5, INK, 600);
    pen.wrap("Explained trade-offs clearly and designed a sensible queue for the payments service.", 28, 468, w - 56, 13.5, 20, MUTED);
    pen.box(28, 520, w - 56, 1, 0, RULE);
    initials(pen, 44, 556, 14, "AR", "#a78bfa", "#6d28d9");
    initials(pen, 66, 556, 14, "ML", "#818cf8", "#4338ca");
    pen.text("2 of 2 hiring managers submitted", 92, 561, 13, INK, 600);
    pen.text("HR can view every rating", w - 28, 586, 11.5, MUTED, 500, "right");
  });
}

export function avatarTexture(p: Painter, letters: string, from: string, to: string, badge: "check" | "eye") {
  return p.texture(128, 128, (pen) => {
    pen.circle(64, 64, 58, "rgba(255,255,255,0.95)");
    initials(pen, 64, 64, 52, letters, from, to);
    pen.circle(102, 100, 20, "#ffffff");
    if (badge === "check") { pen.circle(102, 100, 15, VIOLET); pen.check(102, 100, 13, "#ffffff", 3); return; }
    const { g } = pen;
    g.strokeStyle = VIOLET; g.lineWidth = 3;
    g.beginPath(); g.ellipse(102, 100, 12, 7.5, 0, 0, Math.PI * 2); g.stroke();
    pen.circle(102, 100, 3.6, VIOLET);
  });
}

/** Where the candidate's signature goes on the offer letter, in canvas pixels. */
export const SIGN_LINE = { x0: 270, x1: 470, y: 600 };

export function offerTexture(p: Painter) {
  return p.texture(510, 660, (pen, w, h) => {
    paper(pen, w, h);
    brandTile(pen, 32, 30, 40);
    pen.text("Offer of employment", 86, 50, 21, INK, 650);
    pen.text("15 Jan 2027", 86, 70, 13, MUTED);
    pen.box(32, 96, w - 64, 1, 0, RULE);
    pen.text("Dear Daniel Tan,", 32, 130, 14.5, INK, 600);
    pen.wrap("We're delighted to offer you the role of Senior Backend Engineer. The terms of your offer are set out below.", 32, 156, w - 64, 13.5, 20, MUTED);
    pen.box(32, 204, w - 64, 196, 16, "#f7f4fe", "#e6dffb", 1.5);
    const terms: [string, string][] = [["Position", "Senior Backend Engineer"], ["Start date", "1 Feb 2027"], ["Monthly salary", "RM 11,500"], ["Reporting to", "Aisyah Rahman"]];
    terms.forEach(([label, value], index) => {
      const y = 240 + index * 44;
      pen.text(label, 52, y, 12.5, MUTED, 500);
      pen.text(value, w - 52, y, 14.5, INK, 650, "right");
      if (index < 3) pen.box(52, y + 16, w - 104, 1, 0, "#e9e3f8");
    });
    pen.bars(32, 428, [420, 390, 300], 18, 7, "#e4def2");
    // Company signature, already signed.
    const { g } = pen;
    g.strokeStyle = "#3b2a8a"; g.lineWidth = 2.2; g.lineCap = "round";
    g.beginPath(); g.moveTo(40, 590); g.bezierCurveTo(60, 548, 78, 612, 96, 580); g.bezierCurveTo(110, 556, 124, 604, 150, 578); g.bezierCurveTo(166, 566, 182, 590, 210, 572); g.stroke();
    pen.box(32, SIGN_LINE.y, 200, 1.5, 0, "#cfc6ea");
    pen.text("For the company, Hana Rahman", 32, 622, 12, MUTED);
    pen.box(SIGN_LINE.x0, SIGN_LINE.y, SIGN_LINE.x1 - SIGN_LINE.x0, 1.5, 0, "#cfc6ea");
    pen.text("Accepted, Daniel Tan", SIGN_LINE.x0, 622, 12, MUTED);
  });
}

export function hiredTexture(p: Painter) {
  return p.texture(340, 108, (pen, w, h) => {
    pen.box(2, 2, w - 4, h - 4, 52, pen.linear(0, 0, w, h, [[0, "#fff0e6"], [1, "#f6c9b0"]]), "rgba(255,255,255,0.8)", 2);
    pen.circle(54, h / 2, 30, "#ffffff");
    pen.check(54, h / 2, 24, "#c2410c", 4.5);
    pen.text("Hired", 100, 56, 32, "#3b1d10", 700);
    pen.text("Daniel Tan, Senior Backend Engineer", 101, 80, 13, "#7c3f22", 500);
  });
}

/* ---------- the world: road, light and ground ---------- */

export function roadTextures(p: Painter) {
  const draw = (glow: boolean) => (pen: Pen, w: number, h: number) => {
    const { g } = pen;
    g.fillStyle = glow ? "#000000" : "#1a1234"; g.fillRect(0, 0, w, h);
    if (!glow) { g.fillStyle = "rgba(255,255,255,0.025)"; for (let i = 0; i < 260; i++) g.fillRect((i * 97) % w, (i * 53) % h, 1.5, 1.5); }
    g.fillStyle = glow ? "#a78bfa" : "#7c66c8";
    g.fillRect(6, 0, 5, h); g.fillRect(w - 11, 0, 5, h);
    g.fillStyle = glow ? "#e9e2ff" : "#cfc4f5";
    g.fillRect(w / 2 - 3, 0, 6, h * 0.42);
  };
  const map = p.texture(128, 256, draw(false));
  const glow = p.texture(128, 256, draw(true));
  [map, glow].forEach(texture => { texture.wrapS = THREE.ClampToEdgeWrapping; texture.wrapT = THREE.RepeatWrapping; });
  return { map, glow };
}

export function beamTexture(p: Painter) {
  return p.texture(8, 256, (pen, w, h) => {
    pen.g.fillStyle = pen.linear(0, h, 0, 0, [[0, "rgba(196,181,253,0.95)"], [0.35, "rgba(167,139,250,0.35)"], [1, "rgba(139,92,246,0)"]]);
    pen.g.fillRect(0, 0, w, h);
  });
}

export function radialTexture(p: Painter, inner: string, outer: string) {
  return p.texture(128, 128, (pen) => {
    const gradient = pen.g.createRadialGradient(64, 64, 0, 64, 64, 64);
    gradient.addColorStop(0, inner); gradient.addColorStop(1, outer);
    pen.g.fillStyle = gradient; pen.g.fillRect(0, 0, 128, 128);
  });
}

export function groundTexture(p: Painter) {
  const texture = p.texture(64, 64, (pen) => {
    pen.g.fillStyle = "#130c28"; pen.g.fillRect(0, 0, 64, 64);
    pen.circle(32, 32, 1.6, "#3a2c66");
  });
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  return texture;
}

export function scanTexture(p: Painter) {
  return p.texture(4, 128, (pen) => {
    pen.g.fillStyle = pen.linear(0, 0, 0, 128, [[0, "rgba(139,92,246,0)"], [0.5, "rgba(214,204,255,1)"], [1, "rgba(139,92,246,0)"]]);
    pen.g.fillRect(0, 0, 4, 128);
  });
}
