// Parse the first column of an .xlsx/.csv file in the browser (skip header).
// The (large) SheetJS library is lazy-loaded on first use so it doesn't bloat
// the initial page load.

/** Read the first column of the first sheet, skipping the header row. */
export async function parseFirstColumn(file: File): Promise<string[]> {
  const XLSX = await import("xlsx");
  const buffer = await file.arrayBuffer();
  // SheetJS auto-detects .xlsx and .csv from the bytes.
  const workbook = XLSX.read(buffer, { type: "array" });
  const sheetName = workbook.SheetNames[0];
  if (!sheetName) return [];

  const sheet = workbook.Sheets[sheetName];
  const rows = XLSX.utils.sheet_to_json<unknown[]>(sheet, {
    header: 1,
    blankrows: false,
  });

  const numbers: string[] = [];
  // Start at 1 to skip the header row.
  for (let i = 1; i < rows.length; i++) {
    const cell = rows[i]?.[0];
    if (cell === null || cell === undefined) continue;
    const text = String(cell).trim();
    if (text) numbers.push(text);
  }
  return numbers;
}

/** Split an array into fixed-size chunks. */
export function chunk<T>(items: T[], size: number): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < items.length; i += size) {
    out.push(items.slice(i, i + size));
  }
  return out;
}
