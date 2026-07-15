// Generates sample_output/newsletter.docx from data/sample_newsletter_structure.json
const fs = require("fs");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, Table, TableRow, TableCell,
  WidthType, ShadingType, BorderStyle, ExternalHyperlink, AlignmentType, PageOrientation,
} = require("docx");

const structure = JSON.parse(fs.readFileSync("data/sample_newsletter_structure.json", "utf8"));

const ACCENT = "1F6F3D";      // deep green - FMCG/growth associations
const ACCENT_LIGHT = "E9F5EC";
const GREY = "6B7280";
const DARK = "1A202C";

function todayStr() {
  const d = new Date();
  return d.toLocaleDateString("en-US", { day: "2-digit", month: "long", year: "numeric" });
}

function hr() {
  return new Paragraph({
    border: { bottom: { color: "CBD5E0", space: 1, style: BorderStyle.SINGLE, size: 6 } },
    spacing: { after: 200 },
  });
}

function sourceLine(sourceLabel, url, extra) {
  const runs = [
    new TextRun({ text: "Source: ", italics: true, size: 18, color: GREY }),
    new TextRun({ text: sourceLabel, italics: true, size: 18, color: GREY }),
  ];
  if (extra) runs.push(new TextRun({ text: extra, italics: true, size: 18, color: GREY }));
  return new Paragraph({
    children: [
      ...runs,
      new TextRun({ text: "  ·  ", size: 18, color: GREY }),
      new ExternalHyperlink({
        link: url,
        children: [new TextRun({ text: "Read more", size: 18, color: "2563EB", underline: {} })],
      }),
    ],
    spacing: { after: 220 },
  });
}

const children = [];

// ---- Title block ----
children.push(
  new Paragraph({
    children: [new TextRun({ text: "FMCG Deal Intelligence", bold: true, size: 40, color: ACCENT })],
    spacing: { after: 40 },
  }),
  new Paragraph({
    children: [new TextRun({ text: `Weekly Newsletter — ${todayStr()}`, size: 24, color: DARK })],
    spacing: { after: 20 },
  }),
  new Paragraph({
    children: [new TextRun({ text: `Covering deal activity from the ${structure.period_covered}`, italics: true, size: 20, color: GREY })],
    spacing: { after: 260 },
  }),
  hr(),
);

// ---- Headline Deals ----
children.push(
  new Paragraph({
    children: [new TextRun({ text: "Headline Deals", bold: true, size: 28, color: ACCENT })],
    spacing: { before: 120, after: 180 },
  }),
);

structure.headline_deals.forEach((d, idx) => {
  const titleText = d.deal_size ? `${d.title}  (${d.deal_size})` : d.title;
  children.push(
    new Paragraph({
      children: [new TextRun({ text: `${idx + 1}. ${titleText}`, bold: true, size: 24, color: DARK })],
      spacing: { before: 160, after: 80 },
    }),
    new Paragraph({
      children: [new TextRun({ text: d.blurb, size: 22, color: DARK })],
      spacing: { after: 80 },
    }),
    sourceLine(
      d.source,
      d.url,
      d.also_reported_by && d.also_reported_by.length
        ? `  ·  also reported by ${d.also_reported_by.join(", ")}  ·  Credibility: ${d.credibility_label}`
        : `  ·  Credibility: ${d.credibility_label}`
    ),
  );
});

children.push(hr());

// ---- Other sections, grouped by deal type ----
const sectionOrder = ["Acquisitions", "Investments & Funding", "Divestitures & Spin-offs", "Mergers & Joint Ventures", "Other Deal Activity"];
sectionOrder.forEach((section) => {
  const items = structure.other_activity[section];
  if (!items || items.length === 0) return;

  children.push(
    new Paragraph({
      children: [new TextRun({ text: section, bold: true, size: 26, color: ACCENT })],
      spacing: { before: 200, after: 140 },
    }),
  );

  items.forEach((it) => {
    const titleText = it.deal_size ? `${it.title}  (${it.deal_size})` : it.title;
    children.push(
      new Paragraph({
        children: [
          new TextRun({ text: "•  ", bold: true, size: 22, color: ACCENT }),
          new TextRun({ text: titleText, bold: true, size: 22, color: DARK }),
        ],
        spacing: { before: 100, after: 40 },
        indent: { left: 120 },
      }),
      new Paragraph({
        children: [new TextRun({ text: it.blurb, size: 20, color: DARK })],
        spacing: { after: 40 },
        indent: { left: 260 },
      }),
      new Paragraph({
        children: [
          new TextRun({ text: `${it.source}  ·  Credibility: ${it.credibility_label}`, italics: true, size: 18, color: GREY }),
        ],
        spacing: { after: 140 },
        indent: { left: 260 },
      }),
    );
  });
});

// ---- Methodology footer ----
children.push(
  hr(),
  new Paragraph({
    children: [new TextRun({ text: "Methodology & sources", bold: true, size: 22, color: ACCENT })],
    spacing: { before: 100, after: 100 },
  }),
  new Paragraph({
    children: [new TextRun({
      text: "Sourced via automated aggregation of public FMCG deal news; de-duplicated (exact + near-duplicate clustering), filtered for FMCG-sector deal relevance, and scored for source credibility (tiered publisher list, boosted by independent multi-source corroboration). Full pipeline logic in the accompanying GitHub repository's README.",
      size: 18, color: GREY,
    })],
    spacing: { after: 60 },
  }),
  new Paragraph({
    children: [new TextRun({
      text: `Generated ${structure.generated_at}Z  ·  ${structure.stats.total_items_after_filtering} deal-relevant items after de-duplication & relevance filtering.`,
      size: 18, color: GREY, italics: true,
    })],
  }),
);

const doc = new Document({
  sections: [{
    properties: {
      page: {
        size: { width: 12240, height: 15840 }, // US Letter
        margin: { top: 1000, bottom: 1000, left: 1100, right: 1100 },
      },
    },
    children,
  }],
});

Packer.toBuffer(doc).then((buf) => {
  fs.writeFileSync("sample_output/newsletter.docx", buf);
  console.log("Wrote sample_output/newsletter.docx");
});
