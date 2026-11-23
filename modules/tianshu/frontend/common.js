/* 天枢前端公共函数：只做转义与受限 Markdown 渲染，禁止直接注入原始 HTML。 */

function escapeHtml(text) {
  return String(text == null ? '' : text).replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[ch]);
}

function mdInline(text) {
  return String(text).split(/(`[^`\n]+`)/g).map(part => {
    if (/^`[^`\n]+`$/.test(part)) return '<code>' + part.slice(1, -1) + '</code>';
    let html = part;
    html = html.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    html = html.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/__([^_\n]+)__/g, '<strong>$1</strong>');
    html = html.replace(/~~([^~\n]+)~~/g, '<del>$1</del>');
    html = html.replace(/(^|[^*\w])\*([^*\n]+)\*(?!\*)/g, '$1<em>$2</em>');
    html = html.replace(/(^|[^_\w])_([^_\n]+)_(?!_)/g, '$1<em>$2</em>');
    return html;
  }).join('');
}

function splitTableRow(line) {
  let text = line.trim();
  if (text.startsWith('|')) text = text.slice(1);
  if (text.endsWith('|')) text = text.slice(0, -1);
  return text.split('|').map(cell => cell.trim());
}

function renderMarkdown(source) {
  const lines = escapeHtml(source).replace(/\r\n?/g, '\n').split('\n');
  let html = '';
  let paragraph = [];
  let listTag = '';
  let inCode = false;
  let codeLines = [];

  function flushParagraph() {
    if (!paragraph.length) return;
    html += '<p>' + mdInline(paragraph.join('\n')).replace(/\n/g, '<br>') + '</p>';
    paragraph = [];
  }
  function closeList() {
    if (!listTag) return;
    html += '</' + listTag + '>';
    listTag = '';
  }
  function flushBlocks() {
    flushParagraph();
    closeList();
  }

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    if (/^```/.test(trimmed)) {
      if (inCode) {
        html += '<pre class="md-code"><code>' + codeLines.join('\n') + '</code></pre>';
        inCode = false;
        codeLines = [];
      } else {
        flushBlocks();
        inCode = true;
        codeLines = [];
      }
      continue;
    }
    if (inCode) {
      codeLines.push(line);
      continue;
    }
    if (!trimmed) {
      flushBlocks();
      continue;
    }

    const heading = /^(#{1,6})\s+(.*)$/.exec(trimmed);
    if (heading) {
      flushBlocks();
      const level = heading[1].length;
      html += '<h' + level + '>' + mdInline(heading[2].trim()) + '</h' + level + '>';
      continue;
    }

    if (/^([-*_])\s*\1\s*\1(\s*\1)*$/.test(trimmed)) {
      flushBlocks();
      html += '<hr>';
      continue;
    }

    const headerCells = trimmed.includes('|') ? splitTableRow(trimmed) : [];
    const sepCells = i + 1 < lines.length ? splitTableRow(lines[i + 1]) : [];
    if (
      headerCells.length > 0
      && sepCells.length === headerCells.length
      && sepCells.every(cell => /^:?-{3,}:?$/.test(cell.replace(/\s/g, '')))
    ) {
      flushBlocks();
      const aligns = sepCells.map(cell => {
        const value = cell.replace(/\s/g, '');
        if (value.startsWith(':') && value.endsWith(':')) return 'center';
        if (value.endsWith(':')) return 'right';
        return '';
      });
      let table = '<div class="md-table-wrap"><table><thead><tr>';
      headerCells.forEach((cell, index) => {
        table += '<th' + (aligns[index] ? ' style="text-align:' + aligns[index] + '"' : '') + '>'
          + mdInline(cell) + '</th>';
      });
      table += '</tr></thead><tbody>';
      i += 2;
      while (i < lines.length && lines[i].trim() && lines[i].includes('|')) {
        const cells = splitTableRow(lines[i]);
        table += '<tr>';
        headerCells.forEach((_, index) => {
          table += '<td' + (aligns[index] ? ' style="text-align:' + aligns[index] + '"' : '') + '>'
            + mdInline(cells[index] || '') + '</td>';
        });
        table += '</tr>';
        i++;
      }
      i -= 1;
      table += '</tbody></table></div>';
      html += table;
      continue;
    }

    if (/^>\s?/.test(trimmed)) {
      flushParagraph();
      closeList();
      const quote = [];
      while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
        quote.push(lines[i].trim().replace(/^>\s?/, ''));
        i++;
      }
      i -= 1;
      html += '<blockquote>' + mdInline(quote.join('\n')).replace(/\n/g, '<br>') + '</blockquote>';
      continue;
    }

    const ordered = /^(\d+)[.)]\s+(.*)$/.exec(trimmed);
    const bullet = /^[-*+]\s+(.*)$/.exec(trimmed);
    if (ordered || bullet) {
      flushParagraph();
      const tag = ordered ? 'ol' : 'ul';
      if (listTag !== tag) {
        closeList();
        listTag = tag;
        html += '<' + tag + '>';
      }
      html += '<li>' + mdInline(ordered ? ordered[2] : bullet[1]) + '</li>';
      continue;
    }

    closeList();
    paragraph.push(trimmed);
  }

  if (inCode && codeLines.length) {
    html += '<pre class="md-code"><code>' + codeLines.join('\n') + '</code></pre>';
  }
  flushBlocks();
  return html || '<p></p>';
}
