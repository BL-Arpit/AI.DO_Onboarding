// Provide document, spreadsheet, OCR and delivery adapters.
// Infrastructure adapters: bytes/text, tables, documents and delivery. No onboarding routes.
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { mkdtemp, writeFile, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import PDFDocument from "pdfkit";
import { Document, Packer, Paragraph, TextRun } from "docx";
import XLSX from "xlsx";
import nodemailer from "nodemailer";
import { path } from "./expressions.js";
import { fail } from "./store.js";
import { hash, passwordHash, secret } from "./auth.js";
const exec = promisify(execFile);
export async function ocr(bytes, mime) {
  if (mime === "application/pdf") {
    const dir = await mkdtemp(join(tmpdir(), "aido-pdf-"));
    try {
      const source = join(dir, "source.pdf");
      await writeFile(source, bytes);
      const info = await exec("pdfinfo", [source], {
        timeout: 10000,
        maxBuffer: 100000,
      });
      const count = Number(info.stdout.match(/^Pages:\s+(\d+)/m)?.[1]);
      if (count !== 1) fail(422, "Upload one PDF page at a time.");
      await exec(
        "pdftoppm",
        [
          "-f",
          "1",
          "-singlefile",
          "-scale-to",
          "2200",
          "-png",
          source,
          join(dir, "page"),
        ],
        { timeout: 20000, maxBuffer: 1024 * 1024 },
      );
      return await ocr(await readFile(join(dir, "page.png")), "image/png");
    } catch (e) {
      if (e.status) throw e;
      fail(503, "PDF rendering failed. Install Poppler.");
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  }

  if (process.env.DOCUMENT_MODE === "google_vision") {
    if (!process.env.GOOGLE_VISION_API_KEY)
      fail(503, "Configure Google Vision.");
    if (mime === "application/pdf")
      fail(422, "Use local OCR for PDFs or upload a page image to Vision.");
    const response = await fetch(
      "https://vision.googleapis.com/v1/images:annotate?key=" +
        encodeURIComponent(process.env.GOOGLE_VISION_API_KEY),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          requests: [
            {
              image: { content: bytes.toString("base64") },
              features: [{ type: "DOCUMENT_TEXT_DETECTION" }],
            },
          ],
        }),
        signal: AbortSignal.timeout(30000),
      },
    );
    if (!response.ok) fail(502, "Cloud OCR unavailable.");
    const result = (await response.json()).responses?.[0];
    if (result?.error) fail(502, "Cloud OCR rejected this file.");
    return result?.fullTextAnnotation?.text || "";
  }
  const dir = await mkdtemp(join(tmpdir(), "aido-ocr-"));
  try {
    const source = join(dir, "source");
    await writeFile(source, bytes);
    let image = source;
    if (mime === "application/pdf") {
      await exec(
        "pdftoppm",
        [
          "-f",
          "1",
          "-singlefile",
          "-scale-to",
          "2200",
          "-png",
          source,
          join(dir, "page"),
        ],
        { timeout: 20000, maxBuffer: 1024 * 1024 },
      );
      image = join(dir, "page.png");
    }
    const result = await exec(
      process.env.TESSERACT_PATH || "tesseract",
      [image, "stdout", "-l", process.env.TESSERACT_LANG || "eng"],
      { timeout: 25000, maxBuffer: 1024 * 1024 },
    );
    return result.stdout.slice(0, 60000);
  } catch (e) {
    fail(
      503,
      "OCR could not complete. Install Tesseract/Poppler or retry with a clearer image.",
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}
export function mimeOf(bytes, filename) {
  if (bytes.subarray(0, 5).toString() === "%PDF-") return "application/pdf";
  if (
    bytes.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))
  )
    return "image/png";
  if (bytes[0] === 255 && bytes[1] === 216) return "image/jpeg";
  if (
    /\.xlsx?$/i.test(filename) &&
    ((bytes[0] === 80 && bytes[1] === 75) ||
      (bytes[0] === 208 && bytes[1] === 207))
  )
    return filename.toLowerCase().endsWith(".xlsx")
      ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
      : "application/vnd.ms-excel";
  if (/\.docx$/i.test(filename) && bytes[0] === 80 && bytes[1] === 75)
    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  fail(415, "Upload a PDF, PNG, JPEG, XLS/XLSX or DOCX file.");
}
export function workbook(bytes, fields) {
  if (bytes.length > 10 * 1024 * 1024) fail(413, "Workbook too large.");
  const book = XLSX.read(bytes, {
    type: "buffer",
    cellFormula: true,
    sheetRows: 1002,
  });
  const sheet = book.Sheets[book.SheetNames[0]];
  const range = XLSX.utils.decode_range(sheet["!ref"] || "A1");
  if (range.e.r > 1000 || range.e.c > 99)
    fail(422, "Use at most 1000 rows and 100 columns.");
  const raw = XLSX.utils.sheet_to_json(sheet, { defval: "", raw: false });
  const keys = new Map(
    fields
      .filter((f) => !f.archived)
      .flatMap((f) => [
        [f.key.toLowerCase(), f.key],
        [f.label.toLowerCase(), f.key],
      ]),
  );
  const rows = [],
    rejected = [];
  for (let index = 0; index < raw.length; index++) {
    const row = {};
    let issue = "";
    for (const [k, v] of Object.entries(raw[index])) {
      const key = keys.get(k.trim().toLowerCase());
      if (!key) {
        issue = "Unknown column: " + k;
        break;
      }
      row[key] = v;
    }
    for (let c = 0; c <= range.e.c; c++)
      if (sheet[XLSX.utils.encode_cell({ r: index + 1, c })]?.f)
        issue = "Formula cells are not imported.";
    if (issue) rejected.push({ row: index + 2, error: issue });
    else rows.push({ row: index + 2, values: row });
  }
  return { rows, rejected, sheet: book.SheetNames[0] };
}
export function exportTable(rows, columns, kind = "xlsx") {
  const values = [
    columns,
    ...rows.map((row) =>
      columns.map((key) => {
        const v = path(row, key);
        return v && typeof v === "object" ? JSON.stringify(v) : (v ?? "");
      }),
    ),
  ];
  if (kind === "csv")
    return Buffer.from(
      values
        .map((row) =>
          row
            .map((v) => {
              let t = String(v);
              if (/^[=+@\-\t\r]/.test(t.trimStart())) t = "'" + t;
              return '"' + t.replaceAll('"', '""') + '"';
            })
            .join(","),
        )
        .join("\r\n"),
    );
  const sheet = XLSX.utils.aoa_to_sheet(
    values.map((row) => row.map((v) => String(v))),
  );
  for (const cell of Object.values(sheet))
    if (cell && typeof cell === "object" && "v" in cell) {
      cell.t = "s";
      delete cell.f;
    }
  const book = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(book, sheet, "Master");
  return XLSX.write(book, { type: "buffer", bookType: "xlsx" });
}
export async function render(template, context) {
  const terms = context.record.terms || {},
    comp = terms.compensation || [];
  const data = {
    ...context,
    company: context.config.company,
    annual_total: comp
      .reduce((n, x) => n + Number(x.annual_amount || 0), 0)
      .toFixed(2),
    compensation: comp.map((x) => x.label + ": " + x.annual_amount).join("\n"),
  };
  const text = template.replace(/\{\{([a-zA-Z0-9_.]+)\}\}/g, (_, key) =>
    String(path(data, key) ?? ""),
  );
  const pdf = await new Promise((resolve, reject) => {
    const doc = new PDFDocument({ size: "A4", margin: 54 });
    const chunks = [];
    doc.on("data", (c) => chunks.push(c));
    doc.on("end", () => resolve(Buffer.concat(chunks)));
    doc.on("error", reject);
    doc.fontSize(11).text(text);
    doc.end();
  });
  const docx = await Packer.toBuffer(
    new Document({
      sections: [
        {
          children: text
            .split("\n")
            .map((t) => new Paragraph({ children: [new TextRun(t)] })),
        },
      ],
    }),
  );
  return [
    {
      filename: (context.template || "document") + ".pdf",
      mime: "application/pdf",
      bytes: pdf,
    },
    {
      filename: (context.template || "document") + ".docx",
      mime: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      bytes: docx,
    },
  ];
}
export async function sendMail(message) {
  if (process.env.SMTP_HOST) {
    const smtp = nodemailer.createTransport({
      host: process.env.SMTP_HOST,
      port: Number(process.env.SMTP_PORT || 587),
      secure: Number(process.env.SMTP_PORT) === 465,
      requireTLS: Number(process.env.SMTP_PORT) !== 465,
      auth: process.env.SMTP_USER
        ? { user: process.env.SMTP_USER, pass: process.env.SMTP_PASSWORD }
        : undefined,
    });
    await smtp.sendMail({
      ...message,
      from: process.env.MAIL_FROM || process.env.INVITE_FROM,
    });
    return;
  }
  const sender = process.env.INVITE_FROM;
  const credentials = Object.fromEntries(
    ["client_id", "client_secret", "refresh_token"].map((k) => [
      k,
      process.env["GMAIL_" + k.toUpperCase()],
    ]),
  );
  if (!sender || Object.values(credentials).some((v) => !v))
    fail(503, "Configure SMTP or Gmail OAuth delivery.");
  const token = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    body: new URLSearchParams({ ...credentials, grant_type: "refresh_token" }),
    signal: AbortSignal.timeout(10000),
  });
  if (!token.ok) fail(502, "Gmail authorization failed.");
  const transport = nodemailer.createTransport({
    streamTransport: true,
    buffer: true,
    newline: "unix",
  });
  const built = await transport.sendMail({ ...message, from: sender });
  const sent = await fetch(
    "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
    {
      method: "POST",
      headers: {
        Authorization: "Bearer " + (await token.json()).access_token,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ raw: built.message.toString("base64url") }),
      signal: AbortSignal.timeout(15000),
    },
  );
  if (!sent.ok) fail(502, "Email delivery was rejected.");
}
export async function runJob(store, deliver = sendMail) {
  const now = Date.now();
  await store.run(
    "UPDATE jobs SET status='delivery_unknown',lease=0 WHERE status='running' AND lease<?",
    now,
  );
  const job = await store.one(
    "SELECT * FROM jobs WHERE status='pending' AND attempts<5 AND available<=? ORDER BY available,id LIMIT 1",
    now,
  );
  if (!job) return null;
  try {
    await store.batch([
      {
        sql: "UPDATE jobs SET status='running',lease=?,attempts=attempts+1 WHERE id=? AND status='pending'",
        params: [now + 60000, job.id],
        expect: 1,
      },
    ]);
  } catch {
    return null;
  }
  const payload = JSON.parse(job.payload);
  let beganDelivery = false;
  try {
    const user = await store.one(
      "SELECT * FROM users WHERE id=? AND tenant=? AND disabled=0",
      payload.recipient,
      job.tenant,
    );
    if (!user) fail(409, "Recipient no longer available.");
    let message = { to: user.email, subject: "AI.DO notification", text: "" };
    if (job.kind === "invitation") {
      if (!user.must_change) {
        await store.run(
          "UPDATE jobs SET status='completed',result=? WHERE id=?",
          JSON.stringify({ alreadyActivated: true }),
          job.id,
        );
        return { completed: true };
      }
      if (process.env.INVITE_MODE === "link") {
        const token = secret();
        await store.run(
          "INSERT INTO invites(hash,user_id,expires) VALUES(?,?,?)",
          hash(token),
          user.id,
          Date.now() + 86400000,
        );
        message.subject = "Your AI.DO invitation";
        message.text = `Activate your invited account: ${process.env.APP_URL || "http://localhost:3000"}/?invite=${token}`;
      } else {
        const temp = secret().slice(0, 24);
        const password = await passwordHash(temp);
        await store.run(
          "UPDATE users SET password=? WHERE id=? AND must_change=1",
          password,
          user.id,
        );
        message.subject = "Your AI.DO invitation";
        message.text = `Sign in at ${process.env.APP_URL || "http://localhost:3000"}\nEmail: ${user.email}\nTemporary password: ${temp}\nChange it after signing in.`;
      }
    } else {
      const row = await store.one(
        "SELECT * FROM records WHERE id=? AND tenant=?",
        payload.record,
        job.tenant,
      );
      if (!row) fail(409, "Record unavailable.");
      const data = JSON.parse(row.data);
      if (
        payload.required_state &&
        data[payload.state_field] !== payload.required_state
      )
        fail(409, "Delivery record changed.");
      message.subject = payload.subject || "AI.DO notification";
      message.text =
        payload.text || "A document is available in your workspace.";
      message.attachments = [];
      for (const file of data[payload.files_field] || []) {
        const b = await store.one(
          "SELECT * FROM blobs WHERE id=? AND tenant=?",
          file.id,
          job.tenant,
        );
        if (b)
          message.attachments.push({
            filename: b.filename,
            content: Buffer.from(b.bytes),
            contentType: b.mime,
          });
      }
    }
    beganDelivery = true;
    await deliver(message);
    await store.run(
      "UPDATE jobs SET status='completed',lease=0,result=? WHERE id=?",
      JSON.stringify({ accepted: true }),
      job.id,
    );
    await store.audit(
      { id: job.actor, tenant: job.tenant },
      "delivery.accepted",
      { job: job.id },
    );
    return { completed: true };
  } catch (e) {
    // A timeout after transmission may mean acceptance. Never resend automatically.
    const state = beganDelivery
      ? "delivery_unknown"
      : job.attempts >= 4
        ? "failed"
        : "pending";
    await store.run(
      "UPDATE jobs SET status=?,available=?,lease=0,result=? WHERE id=?",
      state,
      Date.now() + 30000,
      JSON.stringify({
        error: "Delivery needs configuration or operator review.",
      }),
      job.id,
    );
    return { status: state };
  }
}
