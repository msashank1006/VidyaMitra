import React from 'react';
import {
  CategoryBarChart,
  DistributionDonutChart,
  FlowchartSteps,
  TrendLineChart,
} from './charts/AnalyticsCharts';

const HTML_TAG_BLOCK_RE = /<(script|style|iframe|object|embed)\b[^>]*>[\s\S]*?<\/\1>/gi;
const BR_TAG_RE = /<br\s*\/?>/gi;
const KNOWN_HTML_TAG_RE =
  /<\/?(?:p|div|span|b|strong|i|em|u|s|ul|ol|li|h[1-6]|table|thead|tbody|tr|th|td|hr|a|img|svg|pre|code|blockquote|font|center)\b[^>]*>/gi;
const DECORATIVE_DIVIDER_RE = /^\s*(?:[-*_~=•·]{3,})\s*$/;
const EMOJI_RE = /\p{Extended_Pictographic}/gu;

function sanitizeProseLine(line) {
  return line
    .replace(EMOJI_RE, '')
    .replace(/[ \t]{2,}/g, ' ');
}

function cleanUnsafeText(raw) {
  if (!raw) return '';
  return String(raw)
    .replace(/\r\n/g, '\n')
    .replace(HTML_TAG_BLOCK_RE, '')
    .replace(BR_TAG_RE, '\n')
    .replace(KNOWN_HTML_TAG_RE, '');
}

function isSafeHttpUrl(url) {
  return /^https?:\/\/[^\s<>"']+$/i.test(String(url || '').trim());
}

function renderInline(text, keyPrefix) {
  if (!text) return null;
  const cleaned = sanitizeProseLine(text);
  const tokens = [];
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*|__[^_]+__|\[[^\]]+\]\([^)]+\)|\*[^*\s][^*]*\*)/g;
  let lastIndex = 0;
  let match;
  let idx = 0;

  while ((match = pattern.exec(cleaned)) !== null) {
    if (match.index > lastIndex) {
      const plain = cleaned.slice(lastIndex, match.index).replace(/\*\*/g, '');
      if (plain) tokens.push(plain);
    }

    const token = match[0];
    const key = `${keyPrefix}-in-${idx++}`;
    if (token.startsWith('`') && token.endsWith('`')) {
      tokens.push(
        <code key={key} className="md-inline-code">
          {token.slice(1, -1)}
        </code>
      );
    } else if (
      (token.startsWith('**') && token.endsWith('**')) ||
      (token.startsWith('__') && token.endsWith('__'))
    ) {
      tokens.push(<strong key={key}>{token.slice(2, -2).trim()}</strong>);
    } else if (token.startsWith('*') && token.endsWith('*')) {
      tokens.push(<em key={key}>{token.slice(1, -1)}</em>);
    } else if (token.startsWith('[')) {
      const linkMatch = token.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      if (linkMatch && isSafeHttpUrl(linkMatch[2])) {
        tokens.push(
          <a
            key={key}
            href={linkMatch[2].trim()}
            target="_blank"
            rel="noopener noreferrer"
            className="md-link"
          >
            {linkMatch[1]}
          </a>
        );
      } else {
        tokens.push(linkMatch ? linkMatch[1] : token);
      }
    }

    lastIndex = pattern.lastIndex;
  }

  if (lastIndex < cleaned.length) {
    const tail = cleaned.slice(lastIndex).replace(/\*\*/g, '');
    if (tail) tokens.push(tail);
  }

  return tokens.length === 1 ? tokens[0] : tokens;
}

function isTableDivider(line) {
  const trimmed = line.trim();
  if (!trimmed.includes('|')) return false;
  const cells = trimmed
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|');
  return cells.length > 0 && cells.every((c) => /^\s*:?-{2,}:?\s*$/.test(c));
}

function parseTableCells(line) {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((c) => c.trim());
}

function splitCodeFences(rawText) {
  const segments = [];
  const fenceRe = /```([a-zA-Z0-9_+-]*)\n?([\s\S]*?)```/g;
  let lastIndex = 0;
  let match;

  while ((match = fenceRe.exec(rawText)) !== null) {
    if (match.index > lastIndex) {
      segments.push({ type: 'markdown', content: rawText.slice(lastIndex, match.index) });
    }
    segments.push({
      type: 'code',
      lang: (match[1] || '').trim(),
      content: match[2].replace(/\n$/, ''),
    });
    lastIndex = fenceRe.lastIndex;
  }

  if (lastIndex < rawText.length) {
    segments.push({ type: 'markdown', content: rawText.slice(lastIndex) });
  }
  return segments;
}

function renderMarkdownBlocks(markdownText, baseKey, compact) {
  const cleaned = cleanUnsafeText(markdownText);
  const lines = cleaned.split('\n');
  const elements = [];
  let i = 0;
  let blockIdx = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed || DECORATIVE_DIVIDER_RE.test(trimmed)) {
      i += 1;
      continue;
    }

    // Headings (#, ##, ###, ####)
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const headingText = headingMatch[2].replace(/#+$/, '').trim();
      const Tag = level <= 2 ? 'h3' : 'h4';
      elements.push(
        <Tag key={`${baseKey}-h-${blockIdx++}`} className={`md-heading md-h${level}`}>
          {renderInline(headingText, `${baseKey}-ht-${blockIdx}`)}
        </Tag>
      );
      i += 1;
      continue;
    }

    // Markdown Table
    if (
      trimmed.includes('|') &&
      i + 1 < lines.length &&
      isTableDivider(lines[i + 1])
    ) {
      const headers = parseTableCells(trimmed);
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].trim().includes('|') && !DECORATIVE_DIVIDER_RE.test(lines[i])) {
        rows.push(parseTableCells(lines[i]));
        i += 1;
      }
      const bKey = `${baseKey}-tbl-${blockIdx++}`;
      elements.push(
        <div key={bKey} className="md-table-wrap">
          <table className="md-table">
            <thead>
              <tr>
                {headers.map((h, hIdx) => (
                  <th key={`${bKey}-th-${hIdx}`}>{renderInline(h, `${bKey}-thc-${hIdx}`)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rIdx) => (
                <tr key={`${bKey}-tr-${rIdx}`}>
                  {headers.map((_, cIdx) => (
                    <td key={`${bKey}-td-${rIdx}-${cIdx}`}>
                      {renderInline(row[cIdx] || '', `${bKey}-tdc-${rIdx}-${cIdx}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // Blockquote
    if (trimmed.startsWith('>')) {
      const quoteLines = [];
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ''));
        i += 1;
      }
      const qKey = `${baseKey}-q-${blockIdx++}`;
      elements.push(
        <blockquote key={qKey} className="md-blockquote">
          {renderInline(quoteLines.join(' '), qKey)}
        </blockquote>
      );
      continue;
    }

    // Unordered list
    if (/^\s*[-*•]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*•]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*•]\s+/, '').trim());
        i += 1;
      }
      const ulKey = `${baseKey}-ul-${blockIdx++}`;
      elements.push(
        <ul key={ulKey} className="md-list">
          {items.map((item, idx) => (
            <li key={`${ulKey}-li-${idx}`}>{renderInline(item, `${ulKey}-lic-${idx}`)}</li>
          ))}
        </ul>
      );
      continue;
    }

    // Ordered list
    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+[.)]\s+/, '').trim());
        i += 1;
      }
      const olKey = `${baseKey}-ol-${blockIdx++}`;
      elements.push(
        <ol key={olKey} className="md-list md-ordered-list">
          {items.map((item, idx) => (
            <li key={`${olKey}-li-${idx}`}>{renderInline(item, `${olKey}-lic-${idx}`)}</li>
          ))}
        </ol>
      );
      continue;
    }

    // Paragraph (collect consecutive non-special lines)
    const paraLines = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !DECORATIVE_DIVIDER_RE.test(lines[i].trim()) &&
      !/^#{1,4}\s+/.test(lines[i].trim()) &&
      !lines[i].trim().startsWith('>') &&
      !/^\s*[-*•]\s+/.test(lines[i]) &&
      !/^\s*\d+[.)]\s+/.test(lines[i]) &&
      !(lines[i].trim().includes('|') && i + 1 < lines.length && isTableDivider(lines[i + 1]))
    ) {
      paraLines.push(lines[i].trim());
      i += 1;
    }
    const pKey = `${baseKey}-p-${blockIdx++}`;
    elements.push(
      <p key={pKey} className={compact ? 'md-paragraph md-paragraph-compact' : 'md-paragraph'}>
        {renderInline(paraLines.join(' '), pKey)}
      </p>
    );
  }

  return elements;
}

function parseValidatedChartBlock(rawJson) {
  try {
    const parsed = JSON.parse(String(rawJson || '').trim());
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null;
    const type = String(parsed.type || '').toLowerCase();
    if (!['bar', 'line', 'donut'].includes(type)) return null;
    const title = cleanUnsafeText(String(parsed.title || '')).trim().slice(0, 90);
    if (!title) return null;
    const dataKind =
      parsed.dataKind === 'student_data' ? 'student_data' : 'illustrative_example';
    if (!Array.isArray(parsed.data) || parsed.data.length === 0 || parsed.data.length > 12) {
      return null;
    }

    const cleanData = [];
    for (const item of parsed.data) {
      if (!item || typeof item !== 'object') return null;
      const label = cleanUnsafeText(String(item.label || '')).trim().slice(0, 48);
      const value = item.value;
      if (
        !label ||
        typeof value !== 'number' ||
        !Number.isFinite(value) ||
        value < 0 ||
        value > 1_000_000
      ) {
        return null;
      }
      cleanData.push({ label, value, score: value });
    }

    return {
      type,
      title,
      dataKind,
      xLabel: cleanUnsafeText(String(parsed.xLabel || '')).trim().slice(0, 48),
      yLabel: cleanUnsafeText(String(parsed.yLabel || '')).trim().slice(0, 48),
      data: cleanData,
    };
  } catch {
    return null;
  }
}

function parseFlowchartSteps(rawFlow) {
  const lines = cleanUnsafeText(String(rawFlow || ''))
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);
  const steps = [];
  for (const line of lines) {
    const parts = line
      .split(/\s*(?:->|→|=>)\s*/)
      .map((s) => sanitizeProseLine(s).trim())
      .filter(Boolean);
    for (const part of parts) {
      if (steps.length < 10) steps.push(part);
    }
  }
  return steps;
}

function renderTrustedAssistantChart(chart, key) {
  const badge = chart.dataKind === 'student_data' ? 'Your Recorded Data' : 'Illustrative Example';
  const badgeTone = chart.dataKind === 'student_data' ? 'purple' : 'info';
  const subtitle =
    chart.dataKind === 'student_data'
      ? 'Based on your recorded VidyaMitra data'
      : 'Conceptual example for illustration (not your personal score)';
  const summaryText = chart.data.map((d) => `${d.label}: ${d.value}`).join(', ');

  if (chart.type === 'donut') {
    return (
      <div key={key} style={{ margin: '0.65rem 0' }}>
        <DistributionDonutChart
          title={chart.title}
          subtitle={subtitle}
          badge={badge}
          badgeTone={badgeTone}
          data={chart.data}
          height={210}
          summaryText={summaryText}
        />
      </div>
    );
  }
  if (chart.type === 'line') {
    return (
      <div key={key} style={{ margin: '0.65rem 0' }}>
        <TrendLineChart
          title={chart.title}
          subtitle={subtitle}
          badge={badge}
          badgeTone={badgeTone}
          data={chart.data}
          seriesLabel={chart.yLabel || 'Value'}
          xLabel={chart.xLabel}
          yLabel={chart.yLabel}
          maxDomain={null}
          height={210}
          summaryText={summaryText}
        />
      </div>
    );
  }
  return (
    <div key={key} style={{ margin: '0.65rem 0' }}>
      <CategoryBarChart
        title={chart.title}
        subtitle={subtitle}
        badge={badge}
        badgeTone={badgeTone}
        data={chart.data}
        primaryLabel={chart.yLabel || 'Value'}
        xLabel={chart.xLabel}
        yLabel={chart.yLabel}
        height={210}
        summaryText={summaryText}
      />
    </div>
  );
}

/**
 * Safely renders structured Markdown text as React elements without dangerouslySetInnerHTML.
 * Supports headings, paragraphs, bullet/numbered lists, tables, blockquotes, fenced code blocks,
 * and strictly validated chart/flowchart blocks rendered via trusted React components.
 */
export default function FormattedContent({ text, compact = false, className = '' }) {
  if (text === null || text === undefined || text === '') {
    return null;
  }

  const raw = String(text);
  const segments = splitCodeFences(raw);

  if (compact && segments.length === 1 && segments[0].type === 'markdown') {
    const blocks = renderMarkdownBlocks(segments[0].content, 'fc-0', true);
    if (blocks.length === 1 && blocks[0].type === 'p') {
      return <span className={`md-content md-compact ${className}`.trim()}>{blocks[0].props.children}</span>;
    }
    return <div className={`md-content md-compact ${className}`.trim()}>{blocks}</div>;
  }

  return (
    <div className={`md-content ${compact ? 'md-compact' : ''} ${className}`.trim()}>
      {segments.map((seg, idx) => {
        if (seg.type === 'code') {
          const lang = seg.lang.toLowerCase();
          if (lang === 'chart') {
            const chartSpec = parseValidatedChartBlock(seg.content);
            if (chartSpec) {
              return renderTrustedAssistantChart(chartSpec, `seg-chart-${idx}`);
            }
            return null;
          }
          if (lang === 'flowchart') {
            const steps = parseFlowchartSteps(seg.content);
            return steps.length > 0 ? (
              <FlowchartSteps key={`seg-flow-${idx}`} title="Workflow" steps={steps} />
            ) : null;
          }
          return (
            <div key={`seg-code-${idx}`} className="md-code-wrap">
              {seg.lang && <div className="md-code-lang">{seg.lang}</div>}
              <pre className="md-code-block">
                <code>{seg.content}</code>
              </pre>
            </div>
          );
        }
        return (
          <React.Fragment key={`seg-md-${idx}`}>
            {renderMarkdownBlocks(seg.content, `seg-${idx}`, compact)}
          </React.Fragment>
        );
      })}
    </div>
  );
}
