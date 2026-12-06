/**
 * Builds a valid multi-page PDF binary in pure TypeScript for isolated unit & E2E tests.
 */
export function buildSamplePdfBytes(pagesText: string[]): Uint8Array {
  const safePages = pagesText.length > 0 ? pagesText : ['Test PDF Document'];

  const objects: string[] = [];
  const pageObjStart = 4;
  const kidsRefs = safePages.map((_, i) => `${pageObjStart + i * 2} 0 R`).join(' ');

  objects.push('1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n');
  objects.push(
    `2 0 obj\n<< /Type /Pages /Kids [ ${kidsRefs} ] /Count ${safePages.length} >>\nendobj\n`,
  );
  objects.push(
    '3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n',
  );

  safePages.forEach((text, idx) => {
    const pageId = pageObjStart + idx * 2;
    const contentId = pageId + 1;
    const escapedLines = text.split('\n').map((line) =>
      line.replace(/\\/g, '\\\\').replace(/\(/g, '\\(').replace(/\)/g, '\\)'),
    );
    const commands = ['BT', '/F1 14 Tf', '56 730 Td', '20 TL'];
    escapedLines.forEach((line, lIdx) => {
      if (lIdx === 0) {
        commands.push(`(${line}) Tj`);
      } else {
        commands.push(`T* (${line}) Tj`);
      }
    });
    commands.push('ET');
    const stream = commands.join('\n');

    objects.push(
      `${pageId} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents ${contentId} 0 R >>\nendobj\n`,
    );
    objects.push(
      `${contentId} 0 obj\n<< /Length ${stream.length} >>\nstream\n${stream}\nendstream\nendobj\n`,
    );
  });

  const header = '%PDF-1.4\n';
  let body = '';
  const offsets: number[] = [0];
  let cursor = header.length;
  for (const obj of objects) {
    offsets.push(cursor);
    body += obj;
    cursor += obj.length;
  }

  const xrefOffset = cursor;
  const xrefRows = [`0000000000 65535 f \n`];
  for (let i = 1; i < offsets.length; i += 1) {
    xrefRows.push(`${String(offsets[i]).padStart(10, '0')} 00000 n \n`);
  }
  const trailer = `xref\n0 ${offsets.length}\n${xrefRows.join('')}trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF\n`;

  const fullAscii = header + body + trailer;
  const bytes = new Uint8Array(fullAscii.length);
  for (let i = 0; i < fullAscii.length; i += 1) {
    bytes[i] = fullAscii.charCodeAt(i) & 0xff;
  }
  return bytes;
}
