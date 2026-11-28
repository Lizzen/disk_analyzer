import { ChevronDown, ChevronUp, ChevronsUpDown } from "lucide-react";
import React from "react";

// Barra de progreso relativa (0-100%)
export function MiniBar({ pct, color, C }) {
  return (
    <div className="flex-1 h-1.5 rounded-full overflow-hidden" style={{ background: C.border }}>
      <div className="h-full rounded-full transition-all duration-500"
           style={{ width: `${Math.min(pct,100)}%`, background: color }} />
    </div>
  );
}

// Icono de ordenación
export function SortIcon({ col, sortCol, sortAsc, C }) {
  if (sortCol !== col) return <ChevronsUpDown size={11} className="opacity-20 ml-0.5" />;
  return sortAsc
    ? <ChevronUp   size={11} className="ml-0.5" style={{ color: C.accentL }} />
    : <ChevronDown size={11} className="ml-0.5" style={{ color: C.accentL }} />;
}

// ── MermaidLightbox: overlay de diagrama ampliado ────────────────────────────
