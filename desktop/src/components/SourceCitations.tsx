import React from 'react';
import { ExternalLink, FileText } from 'lucide-react';

export interface ParsedSourceCitation {
  label: string;
  regionBadge?: string;
  url?: string;
  raw: string;
}

function humanizeProvider(filename: string, url?: string): string {
  const lower = filename.toLowerCase();
  if (lower.startsWith('uc_ipm_') || url?.includes('ipm.ucanr.edu')) {
    return 'UC IPM';
  }
  if (lower.startsWith('cpn_') || url?.includes('cropprotectionnetwork.org')) {
    return 'Crop Protection Network';
  }
  if (lower.startsWith('pnw_') || url?.includes('pnwhandbooks.org')) {
    return 'PNW Handbook';
  }
  if (lower.includes('thong_tu_so_75') || lower.includes('phu_luc_1')) {
    return 'Thông tư 75/2025/TT-BNNMT';
  }
  if (lower.includes('khuyennong') || url?.includes('khuyennongvn.gov.vn')) {
    return 'Khuyến nông Quốc gia';
  }
  if (lower.includes('vaas') || url?.includes('vaas.vn')) {
    return 'Viện KHNN (VAAS)';
  }
  if (lower.includes('croplife') || lower.includes('cuc_bvtv') || url?.includes('croplifevietnam.org')) {
    return 'Cục BVTV & CropLife VN';
  }
  return filename;
}

export function parseSourceCitation(raw: string): ParsedSourceCitation {
  let working = raw.trim();

  // 1. Tách URL gốc nếu có dạng "(https://...)" hoặc "https://..."
  let url: string | undefined;
  const parenUrlMatch = working.match(/\s*\((https?:\/\/[^\s)]+)\)\s*$/);
  if (parenUrlMatch) {
    url = parenUrlMatch[1];
    working = working.slice(0, parenUrlMatch.index).trim();
  } else {
    const bareUrlMatch = working.match(/(https?:\/\/[^\s)]+)/);
    if (bareUrlMatch) {
      url = bareUrlMatch[1];
      working = working.replace(bareUrlMatch[0], '').trim();
    }
  }

  // 2. Tách thẻ đầu "[tomato | US-CA]" hoặc "[general | VN]" hoặc "[general]"
  let regionBadge: string | undefined;
  const tagMatch = working.match(/^\[([^\]]+)\]\s*/);
  if (tagMatch) {
    const parts = tagMatch[1].split('|').map((p) => p.trim());
    if (parts.length >= 2) {
      regionBadge = parts[1];
    }
    working = working.slice(tagMatch[0].length).trim();
  }

  // 3. Làm gọn phần tên file .md kỹ thuật nếu có URL gốc bên ngoài
  const dashIdx = working.indexOf('—');
  if (dashIdx !== -1) {
    const left = working.slice(0, dashIdx).trim();
    const topic = working.slice(dashIdx + 1).trim();
    const displayLeft = url ? humanizeProvider(left, url) : left;
    const label = topic ? `${displayLeft} — ${topic}` : displayLeft;
    return { label, regionBadge, url, raw };
  }

  const label = url ? humanizeProvider(working, url) : working;
  return { label: label || raw, regionBadge, url, raw };
}

interface SourceCitationsProps {
  sources: string[];
  compact?: boolean;
  maxItems?: number;
}

export const SourceCitations: React.FC<SourceCitationsProps> = ({
  sources,
  compact = false,
  maxItems = 4,
}) => {
  const uniqueItems: ParsedSourceCitation[] = [];
  const seenKeys = new Set<string>();

  for (const raw of sources) {
    if (!raw || !raw.trim()) continue;
    const parsed = parseSourceCitation(raw);
    const dedupeKey = parsed.url ? `${parsed.url}::${parsed.label}` : parsed.label;
    if (!seenKeys.has(dedupeKey)) {
      seenKeys.add(dedupeKey);
      uniqueItems.push(parsed);
    }
    if (uniqueItems.length >= maxItems) break;
  }

  if (uniqueItems.length === 0) return null;

  const badgeStyle = (region?: string) => {
    if (!region) return 'bg-slate-200/80 text-slate-700';
    if (region === 'Tài liệu của bạn' || region.toLowerCase() === 'user') {
      return 'bg-violet-100 text-violet-800 border border-violet-200/80';
    }
    if (region.startsWith('VN')) return 'bg-emerald-100 text-emerald-800';
    return 'bg-sky-100 text-sky-800';
  };

  return (
    <div className={`flex flex-wrap gap-1.5 ${compact ? 'mt-1' : 'mt-2'}`}>
      {uniqueItems.map((item, idx) => {
        const inner = (
          <>
            {item.regionBadge && (
              <span
                className={`shrink-0 px-1.5 py-0.5 rounded text-[10px] font-semibold ${badgeStyle(
                  item.regionBadge
                )}`}
              >
                {item.regionBadge}
              </span>
            )}
            <span className="truncate max-w-[230px]">{item.label}</span>
            {item.url ? (
              <ExternalLink
                className="w-3 h-3 shrink-0 text-emerald-700"
                aria-hidden="true"
              />
            ) : (
              <FileText
                className="w-3 h-3 shrink-0 text-slate-400"
                aria-hidden="true"
              />
            )}
          </>
        );

        if (item.url) {
          return (
            <a
              key={idx}
              href={item.url}
              target="_blank"
              rel="noopener noreferrer"
              title={`Mở tài liệu gốc: ${item.label}\n${item.url}`}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-medium bg-white border border-slate-200 text-slate-700 hover:bg-emerald-50 hover:border-emerald-300 hover:text-emerald-900 transition-colors duration-150"
            >
              {inner}
            </a>
          );
        }

        return (
          <span
            key={idx}
            title={item.raw}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-medium bg-slate-100/90 border border-slate-200/80 text-slate-700"
          >
            {inner}
          </span>
        );
      })}
    </div>
  );
};
