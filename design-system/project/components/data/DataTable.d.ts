import * as React from 'react';
/**
 * @startingPoint section="Data" subtitle="Ruled database table with uppercase headers" viewport="700x260"
 */
export interface DataTableColumn { key: string; label: React.ReactNode; nowrap?: boolean; muted?: boolean; /** Right-aligned tabular figures */ numeric?: boolean; width?: number | string; }
export interface DataTableProps {
  columns: DataTableColumn[];
  rows: Array<Record<string, React.ReactNode>>;
  /** Explanatory note under the table */
  caption?: React.ReactNode;
  style?: React.CSSProperties;
}
export function DataTable(props: DataTableProps): JSX.Element;
